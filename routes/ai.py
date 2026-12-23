import json
import os
import secrets
from decimal import Decimal
from flask import Blueprint, current_app, jsonify, request, send_file, session
from auth_utils import log_audit, login_required, sanitize
from extensions import db
from models import ChatbotLog, DamageDetectionReport, Garage, MaintenanceRecord, Vehicle
from services.assistant_service import generate_assistant_reply
from services.compatibility_engine import recommend_parts_for_components
from services.damage_cv import analyze_vehicle_damage_image, get_damage_model_info
from services.geo_service import haversine_km
from services.maintenance_engine import (
    calculate_health_score,
    compute_predictions,
    get_ml_metadata,
    run_ml_prediction_for_vehicle,
)
from services.storage_service import save_public_image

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
    return jsonify({"success": True, "data": preds, "ml_metadata": get_ml_metadata()})


@ai_bp.route("/api/ml/metrics", methods=["GET"])
def api_ml_metrics():
    return jsonify({"success": True, "data": get_ml_metadata()})


@ai_bp.route("/api/damage/model-info", methods=["GET"])
def api_damage_model_info():
    return jsonify({"success": True, "data": get_damage_model_info()})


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
    if vehicle_id:
        v = Vehicle.query.filter_by(id=vehicle_id, user_id=session["user_id"], is_active=True).first()
        if not v:
            vehicle_id = None

    lat = request.form.get("lat", type=float)
    lng = request.form.get("lng", type=float)
    garages = Garage.query.filter_by(is_active=True, is_available=True).all()
    rec_garage = None
    if garages:
        if lat is not None and lng is not None:
            rec_garage = sorted(garages, key=lambda g: haversine_km(lat, lng, g.lat or lat, g.lng or lng))[0]
        else:
            rec_garage = garages[0]

    reports_out = []
    for f in files[:4]:
        try:
            rel_orig = save_public_image(f, subdir="damage", max_mb=10)
        except ValueError as exc:
            return jsonify({"success": False, "message": str(exc)}), 400

        abs_orig = os.path.join(current_app.root_path, rel_orig)
        ann_name = f"ann_{secrets.token_hex(6)}.jpg"
        rel_ann = f"static/uploads/damage_annotated/{ann_name}"
        abs_ann = os.path.join(current_app.root_path, rel_ann)

        try:
            res = analyze_vehicle_damage_image(abs_orig, abs_ann, f"/{rel_ann}")
        except Exception as exc:
            return jsonify({"success": False, "message": f"Damage CV processing error: {exc}"}), 500

        rep = DamageDetectionReport(
            user_id=session["user_id"], vehicle_id=vehicle_id,
            original_image_path=f"/{rel_orig}", annotated_image_path=res["annotated_image_path"],
            model_version=res["model_version"], is_confident=bool(res["is_confident"]),
            detections_json=json.dumps(res["detections"]), overall_severity=res["overall_severity"],
            estimated_cost_min=Decimal(str(res["estimated_cost_min"])),
            estimated_cost_max=Decimal(str(res["estimated_cost_max"])),
            recommended_garage_id=rec_garage.id if rec_garage else None,
            disclaimer=res["disclaimer"],
        )
        db.session.add(rep)
        db.session.flush()
        d = rep.to_dict()
        d["recommended_garage"] = rec_garage.to_dict() if rec_garage else None
        reports_out.append(d)

    db.session.commit()
    log_audit("damage_analysis_run", "damage_report", reports_out[0]["id"], {"count": len(reports_out)})
    return jsonify({"success": True, "data": reports_out[0] if len(reports_out) == 1 else reports_out, "reports": reports_out})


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
    abs_path = os.path.join(current_app.root_path, rep.annotated_image_path.lstrip("/"))
    if not os.path.exists(abs_path):
        return jsonify({"success": False, "message": "Image file not found"}), 404
    return send_file(abs_path, mimetype="image/jpeg", as_attachment=True, download_name=f"AutoCare_Damage_{rid}.jpg")


@ai_bp.route("/api/assistant/chat", methods=["POST"])
@ai_bp.route("/api/chatbot", methods=["POST"])
def api_assistant_chat():
    data = request.get_json() or {}
    message = sanitize(data.get("message", ""))
    language = sanitize(data.get("language", session.get("lang", "en"))).lower()
    if language not in ("en", "hi", "te"):
        language = "en"
    if not message:
        return jsonify({"success": False, "message": "Please enter a message"}), 400
    uid = session.get("user_id")
    res = generate_assistant_reply(message, language=language, user_id=uid)
    db.session.add(ChatbotLog(user_id=uid, language=language, message=message, response=res["reply"], source=res["source"]))
    db.session.commit()
    return jsonify({"success": True, "data": res})
