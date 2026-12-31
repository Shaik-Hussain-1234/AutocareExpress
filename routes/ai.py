import json
import os
import secrets
from decimal import Decimal
from flask import Blueprint, current_app, jsonify, request, send_file, session
from auth_utils import log_audit, login_required, sanitize
from extensions import db, limiter
from models import ChatbotLog, DamageDetectionReport, Garage, MaintenanceRecord, Vehicle
from services.assistant_service import generate_assistant_reply
from services.compatibility_engine import recommend_parts_for_components
import os
from services.visual_parts import inspect_parts, classify
from services.location_discovery import valid_coords
from services.damage_cv import analyze_vehicle_damage_image, get_damage_model_info
from services.geo_service import haversine_km
from services.maintenance_engine import (
    calculate_health_score,
    compute_predictions,
    get_ml_metadata,
    run_ml_prediction_for_vehicle, infer_general_maintenance,
)
from services.pdf_service import build_damage_assessment_pdf
from services.storage_service import save_private_image, private_image_path

ai_bp = Blueprint("ai", __name__)


@ai_bp.route("/api/vehicles/<int:vid>/health", methods=["GET"])
@login_required
def api_vehicle_health(vid):
    v = Vehicle.query.filter_by(id=vid, user_id=session["user_id"], is_active=True).first()
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    health = calculate_health_score(v.id)
    flagged = [b["component"] for b in health.get("breakdown", []) if b["status"] in ("red", "yellow")]
    compat_parts = recommend_parts_for_components(v, flagged, limit=6) if flagged else []
    return jsonify({"success": True, "data": {**health, "vehicle": v.to_dict(), "recommended_compatible_parts": compat_parts}})


@ai_bp.route("/api/vehicles/<int:vid>/maintenance", methods=["GET"])
@login_required
def api_vehicle_maintenance(vid):
    v = Vehicle.query.filter_by(id=vid, user_id=session["user_id"], is_active=True).first()
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    health = calculate_health_score(v.id)
    predictions = compute_predictions(v.id)
    history = MaintenanceRecord.query.filter_by(vehicle_id=v.id).order_by(MaintenanceRecord.service_date.desc()).limit(30).all()
    return jsonify({
        "success": True,
        "data": {
            "vehicle": v.to_dict(), "health": health, "predictions": predictions,
            "history": [h.to_dict() for h in history], "ml_metadata": get_ml_metadata(),
        },
    })


@ai_bp.route("/api/vehicles/<int:vid>/maintenance", methods=["POST"])
@login_required
def api_log_maintenance(vid):
    v = Vehicle.query.filter_by(id=vid, user_id=session["user_id"], is_active=True).first()
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    data = request.get_json() or {}
    comp = sanitize(data.get("component", ""))
    sdate = sanitize(data.get("service_date", ""))
    if not comp or not sdate:
        return jsonify({"success": False, "message": "Component and service date are required"}), 400
    rec = MaintenanceRecord(
        vehicle_id=v.id, component=comp, service_date=sdate,
        odometer_at_service=max(0, int(data.get("odometer_at_service") or 0)),
        cost=Decimal(str(data.get("cost") or 0)),
        parts_replaced=sanitize(data.get("parts_replaced", "")),
        notes=sanitize(data.get("notes", "")),
    )
    db.session.add(rec)
    db.session.commit()
    return jsonify({"success": True, "data": rec.to_dict()}), 201


@ai_bp.route("/api/vehicles/<int:vid>/predict-ml", methods=["POST"])
@login_required
def api_predict_ml(vid):
    v = Vehicle.query.filter_by(id=vid, user_id=session["user_id"], is_active=True).first()
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    preds = run_ml_prediction_for_vehicle(v.id)
    return jsonify({"success": True, "data": preds, "model_assessment": next((p["model_assessment"] for p in preds if "model_assessment" in p),{"status":"unavailable"}), "ml_metadata": get_ml_metadata()})


@ai_bp.route("/api/ml/metrics", methods=["GET"])
def api_ml_metrics():
    return jsonify({"success": True, "data": get_ml_metadata()})


@ai_bp.route("/api/damage/model-info", methods=["GET"])
def api_damage_model_info():
    return jsonify({"success": True, "data": get_damage_model_info()})


REPAIR_COST_TABLE = {
    "minor_scratch": (500, 2500, "Touch-up & polishing"),
    "small_dent": (1000, 4000, "Paintless dent pulling & refinishing"),
    "bumper_damage": (2000, 12000, "Bumper repair or replacement"),
    "headlight_broken": (2500, 18000, "Headlight assembly replacement & alignment"),
    "bonnet_damage": (3000, 12000, "Bonnet denting & booth painting"),
    "windshield_crack": (4000, 22000, "Windshield glass replacement & sealing"),
    "front_collision": (8000, 45000, "Comprehensive front-end mechanical & body inspection"),
}


@ai_bp.route("/api/damage/analyze", methods=["POST"])
@login_required
def api_analyze_damage():
    files = request.files.getlist("images")
    if not files and "image" in request.files:
        files = [request.files["image"]]
    files = [f for f in files if f and f.filename]
    if not files:
        return jsonify({"success": False, "message": "Please upload or capture at least one vehicle photo"}), 400

    vehicle_id = request.form.get("vehicle_id", type=int)
    v = None
    if vehicle_id:
        v = Vehicle.query.filter_by(id=vehicle_id, user_id=session["user_id"], is_active=True).first()
        if not v:
            vehicle_id = None

    reported_part = sanitize(request.form.get("damaged_component", "")).lower()
    safety_flags = [s.strip().lower() for s in request.form.get("safety_flags", "").split(",") if s.strip()]
    critical_flags = {"coolant_leak","engine_oil_leak","fluid_leak", "smoke_fire", "airbags", "wheel_displaced", "steering_abnormal", "brakes_abnormal", "front_damage", "ev_battery_impact", "not_starting"}
    has_critical = bool(set(safety_flags) & critical_flags) or reported_part == "front_collision"

    lat = request.form.get("lat", type=float)
    lng = request.form.get("lng", type=float)
    garages = Garage.query.filter_by(is_active=True, is_available=True).all()
    garages = [g for g in garages if valid_coords(lat,lng) and valid_coords(g.lat,g.lng)
               and haversine_km(lat,lng,g.lat,g.lng)<=50 and not g.is_demo]
    garages.sort(key=lambda g:haversine_km(lat,lng,g.lat,g.lng))
    rec_garage = garages[0] if garages else None

    reports_out = []
    for f in files[:6]:
        try:
            rel_orig = save_private_image(f, session["user_id"], "damage", max_mb=10)
        except ValueError as exc:
            return jsonify({"success": False, "message": str(exc)}), 400

        abs_orig = private_image_path(rel_orig)
        ann_name = f"ann_{secrets.token_hex(6)}.jpg"
        rel_ann = f"user_{session['user_id']}/damage/{ann_name}"
        abs_ann = private_image_path(rel_ann)

        try:
            res = analyze_vehicle_damage_image(abs_orig, abs_ann, f"/api/private-image/{rel_ann}")
        except Exception as exc:
            return jsonify({"success": False, "message": f"Damage CV processing error: {exc}"}), 500

        if request.form.get("cloud")=="yes" and os.getenv("OPENAI_API_KEY"):
            try:
                rows=inspect_parts(abs_orig)
                if rows:
                    res.update(detections=rows,overall_severity=classify(rows),
                               model_version="cloud-visual-screen",is_confident=False,
                               estimated_cost_min=0,estimated_cost_max=0,
                               disclaimer="Visual suggestions only. Confirm each finding with a mechanic.")
            except Exception:
                res["disclaimer"]="Cloud analysis unavailable. Showing local results only."
        cmin = res["estimated_cost_min"]
        cmax = res["estimated_cost_max"]
        cost_note = None
        if cmax == 0 and reported_part in REPAIR_COST_TABLE:
            cmin, cmax, cost_note = REPAIR_COST_TABLE[reported_part]
        elif cmax == 0:
            cost_note = "Inspection required for an accurate repair estimate."

        if has_critical or res["overall_severity"] == "severe":
            safety_level = "RED"
            safety_msg = "Potentially unsafe vehicle condition. Do not drive the vehicle until professionally inspected."
        elif res["overall_severity"]=="minor" and not safety_flags and reported_part in ("","minor_scratch"):
            safety_level="AMBER"
            safety_msg="Only surface scratches identified. If a professional confirms roadworthiness, visit the nearest workshop."
        else:
            safety_level = "AMBER"
            safety_msg = "Vehicle roadworthiness cannot be confirmed. Arrange a professional inspection before driving."
        reported = [flag.replace("_"," ") for flag in safety_flags if flag in critical_flags]
        if reported_part in REPAIR_COST_TABLE:
            reported.insert(0,reported_part.replace("_"," "))
        rep_notes=safety_level+" · "+safety_msg+" "+res["disclaimer"]
        if reported:
            rep_notes+=" Reported by owner: "+", ".join(reported)
        rep = DamageDetectionReport(
            user_id=session["user_id"], vehicle_id=vehicle_id,
            original_image_path=f"/api/private-image/{rel_orig}", annotated_image_path=res["annotated_image_path"],
            model_version=res["model_version"], is_confident=bool(res["is_confident"]),
            detections_json=json.dumps(res["detections"]), overall_severity=res["overall_severity"],
            estimated_cost_min=Decimal(str(cmin)),
            estimated_cost_max=Decimal(str(cmax)),
            recommended_garage_id=rec_garage.id if rec_garage else None,
            disclaimer=rep_notes,
        )
        db.session.add(rep)
        db.session.flush()
        d = rep.to_dict()
        d["recommended_garage"] = rec_garage.to_dict() if rec_garage else None
        d["nearby_workshops"] = [{**g.to_dict(), "distance_km": haversine_km(lat, lng, g.lat, g.lng) if (lat is not None and lng is not None and g.lat and g.lng) else None} for g in garages[:4]]
        d["safety_level"] = safety_level
        d["safety_message"] = safety_msg
        d["reported"]=reported
        d["analysis_note"]=res["disclaimer"]
        d["cost_note"] = cost_note
        reports_out.append(d)

    if any(item["safety_level"]=="RED" for item in reports_out):
        for item in reports_out:
            item.update(safety_level="RED",safety_message="Do not drive. A serious hazard was reported or identified in this assessment. Arrange towing and inspection.")
            record=db.session.get(DamageDetectionReport,item["id"])
            record.disclaimer=item["safety_message"]+" "+item["analysis_note"]+" Reported: "+", ".join(item["reported"])
    db.session.commit()
    log_audit("damage_analysis_run", "damage_report", reports_out[0]["id"], {"count": len(reports_out)})
    return jsonify({"success": True, "data": reports_out[0] if len(reports_out) == 1 else reports_out, "reports": reports_out})


@ai_bp.route("/api/damage/reports/<int:rid>/pdf", methods=["GET"])
@login_required
def api_download_damage_pdf(rid):
    rep = DamageDetectionReport.query.filter_by(id=rid, user_id=session["user_id"]).first()
    if not rep:
        return jsonify({"success": False, "message": "Report not found"}), 404
    v = db.session.get(Vehicle, rep.vehicle_id) if rep.vehicle_id else None
    v_label = f"{v.brand} {v.model} ({v.reg_number})" if v else "Customer Vehicle"
    buf = build_damage_assessment_pdf(rep, v_label)
    return send_file(buf, mimetype="application/pdf", as_attachment=True, download_name=f"AutoCare_Damage_Report_{rid}.pdf")


@ai_bp.route("/api/damage/reports/my", methods=["GET"])
@login_required
def api_my_damage_reports():
    rows = DamageDetectionReport.query.filter_by(user_id=session["user_id"]).order_by(DamageDetectionReport.created_at.desc()).limit(20).all()
    return jsonify({"success": True, "data": [r.to_dict() for r in rows]})


@ai_bp.route("/api/damage/reports/<int:rid>/download", methods=["GET"])
@login_required
def api_download_damage_image(rid):
    rep = DamageDetectionReport.query.filter_by(id=rid, user_id=session["user_id"]).first()
    if not rep:
        return jsonify({"success": False, "message": "Report not found"}), 404
    abs_path = private_image_path(rep.annotated_image_path.removeprefix("/api/private-image/")) if rep.annotated_image_path.startswith("/api/private-image/") else os.path.join(current_app.root_path, rep.annotated_image_path.lstrip("/"))
    if not os.path.exists(abs_path):
        return jsonify({"success": False, "message": "Image file not found"}), 404
    return send_file(abs_path, mimetype="image/jpeg", as_attachment=True, download_name=f"AutoCare_Damage_{rid}.jpg")


@ai_bp.route("/api/assistant/chat", methods=["POST"])
@ai_bp.route("/api/chatbot", methods=["POST"])
@limiter.limit("40 per minute; 160 per hour")
def api_assistant_chat():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify(success=False, message="Invalid request."), 400
    message = data.get("message", "")
    if not isinstance(message, str) or not 1 <= len(message.strip()) <= 1000:
        return jsonify(success=False, message="Enter a message of 1 to 1000 characters."), 400
    message = message.strip()
    language = data.get("language", session.get("lang", "en"))
    if language not in ("en", "hi", "te"):
        language = "en"
    from services.assistant_discovery import infer_language
    language=infer_language(message,language)
    loc=data.get("location")
    if isinstance(loc,dict):
        loc={k:loc.get(k) for k in ("lat","lng","label","state")}
        loc["label"]=str(loc.get("label") or "")[:300];loc["state"]=str(loc.get("state") or "")[:100]
    else:loc=None
    uid = session.get("user_id")
    vehicle_id = data.get("vehicle_id")
    if vehicle_id not in (None, ""):
        try:
            vehicle_id = int(vehicle_id)
        except (TypeError, ValueError):
            return jsonify(success=False, message="Invalid vehicle selection."), 400
        if not uid or not Vehicle.query.filter_by(id=vehicle_id, user_id=uid, is_active=True).first():
            return jsonify(success=False, message="Vehicle not found."), 404
    else:
        vehicle_id = None
    res = generate_assistant_reply(message, language=language, user_id=uid,
                                   role=session.get("role", "customer"), vehicle_id=vehicle_id,
                                   external_ai=data.get("external_ai") is True,location=loc,followup=data.get("followup") if isinstance(data.get("followup"),str) else None)
    res["language"]=language
    # Guest questions are not persisted. Signed-in history is private and deletable.
    if uid:
        db.session.add(ChatbotLog(user_id=uid, language=language, message=message,
                                 response=("Live map lookup completed. Search again for current listings." if res["source"]=="live_locations" else res["reply"]), source=res["source"]))
        db.session.commit()
    return jsonify(success=True, data=res)


@ai_bp.route("/api/assistant/history", methods=["GET", "DELETE"])
@login_required
@limiter.limit("60 per hour")
def api_assistant_history():
    rows = ChatbotLog.query.filter_by(user_id=session["user_id"])
    if request.method == "DELETE":
        rows.delete(synchronize_session=False)
        db.session.commit()
        return jsonify(success=True)
    recent = rows.order_by(ChatbotLog.id.desc()).limit(25).all()
    return jsonify(success=True, data=[{"message": row.message, "reply": row.response,
        "source": row.source, "language": row.language,
        "created_at": row.created_at.isoformat() if row.created_at else None} for row in reversed(recent)])


@ai_bp.route("/api/assistant/capabilities", methods=["GET"])
def api_assistant_capabilities():
    return jsonify(success=True, external_ai_available=bool(
        current_app.config.get("AI_ASSISTANT_EXTERNAL_ENABLED") and
        current_app.config.get("GEMINI_API_KEY") and current_app.config.get("GEMINI_MODEL")))

@ai_bp.route("/api/private-image/<path:key>")
@login_required
def serve_private_image(key):
    from models import RepairPhotograph, ServiceBooking, Garage, TowingRequest
    from flask import send_file
    uid=session["user_id"]
    user_root=f"user_{uid}/"
    if not key.startswith(user_root):
        url="/api/private-image/"+key
        photo=RepairPhotograph.query.filter_by(image_path=url).first()
        g=Garage.query.filter_by(owner_user_id=uid).first()
        if not g:return jsonify(success=False,message="Image not found"),404
        repair_allowed=photo and ServiceBooking.query.filter_by(id=photo.booking_id,garage_id=g.id).first()
        booking_allowed=any(url in json.loads(b.photos_json or "[]") for b in ServiceBooking.query.filter_by(garage_id=g.id).filter(ServiceBooking.photos_json.contains(url)).all())
        tow_allowed=any(url in json.loads(t.photos_json or "[]") for t in TowingRequest.query.filter_by(destination_garage_id=g.id).filter(TowingRequest.photos_json.contains(url)).all())
        if not (repair_allowed or booking_allowed or tow_allowed):
            return jsonify(success=False,message="Image not found"),404
    try: path=private_image_path(key)
    except ValueError:return jsonify(success=False,message="Image not found"),404
    if not os.path.isfile(path) or not path.lower().endswith(".jpg"):return jsonify(success=False,message="Image not found"),404
    resp=send_file(path,mimetype="image/jpeg");resp.headers["Cache-Control"]="private, no-store";return resp
