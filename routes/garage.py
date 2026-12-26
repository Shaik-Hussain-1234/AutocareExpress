import os
from datetime import datetime, timedelta, timezone
from flask import Blueprint, current_app, jsonify, request, send_file, session
from auth_utils import log_audit, login_required, sanitize, validate_email, validate_phone, validate_reg_number
from extensions import db
from models import (
    SERVICE_STAGES,
    DamageDetectionReport,
    Invoice,
    MaintenanceRecord,
    Notification,
    Order,
    ServiceBooking,
    SupportTicket,
    TowingRequest,
    User,
    Vehicle,
    VehicleDocument,
    VehicleSpecification,
)
from services.compatibility_engine import recommend_parts_for_components
from services.maintenance_engine import calculate_health_score, compute_predictions
from services.pdf_service import build_vehicle_maintenance_pdf
from services.storage_service import save_private_document, save_public_image

garage_bp = Blueprint("garage", __name__)


def _check_vehicle_owner(vid: int):
    return Vehicle.query.filter_by(id=vid, user_id=session["user_id"], is_active=True).first()


@garage_bp.route("/api/customer/dashboard", methods=["GET"])
@login_required
def api_customer_dashboard():
    uid = session["user_id"]
    u = db.session.get(User, uid)
    vehicles = Vehicle.query.filter_by(user_id=uid, is_active=True).order_by(Vehicle.is_primary.desc()).all()
    bookings = ServiceBooking.query.filter_by(user_id=uid).order_by(ServiceBooking.created_at.desc()).all()
    orders = Order.query.filter_by(user_id=uid).order_by(Order.created_at.desc()).all()
    towing = TowingRequest.query.filter_by(user_id=uid).order_by(TowingRequest.created_at.desc()).all()
    notifs = Notification.query.filter_by(user_id=uid).order_by(Notification.created_at.desc()).limit(8).all()
    invoices = Invoice.query.filter_by(user_id=uid).order_by(Invoice.created_at.desc()).limit(6).all()
    tickets = SupportTicket.query.filter_by(user_id=uid).order_by(SupportTicket.created_at.desc()).limit(5).all()

    active_bookings = [b for b in bookings if b.status not in ("Service completed", "Cancelled", "Rejected")]
    active_orders = [o for o in orders if o.order_status not in ("delivered", "cancelled", "refunded")]
    from models import Payment
    all_payments = Payment.query.filter_by(user_id=uid).order_by(Payment.created_at.desc(),Payment.id.desc()).all()
    # An unpaid estimate is not a payment attempt. Exclude cancelled/rejected
    # references, stale duplicated attempts and paid/refunded references.
    targets={("booking",b.id):b for b in bookings}
    targets.update({("order",o.id):o for o in orders})
    targets.update({("towing",t.id):t for t in towing})
    closed={"cancelled","rejected","cancelled or unavailable","refunded"}
    paid_refs={(p.entity_type,p.entity_id) for p in all_payments if p.status=="paid"}
    pending_refs={}
    for p in all_payments:
        key=(p.entity_type,p.entity_id);target=targets.get(key)
        if target is None or key in paid_refs or p.status not in ("created","pending_offline"):continue
        state=getattr(target,"order_status",getattr(target,"status","")).lower()
        if state in closed or str(target.payment_status).lower() in ("paid","refunded","cancelled"):continue
        pending_refs.setdefault(key,p)
    pending_payments=sum(float(p.amount or 0) for p in pending_refs.values())
    paid_payments=[p for p in all_payments if p.status=="paid"]
    svc_spend=sum(float(p.paid_amount or 0) for p in paid_payments if p.entity_type=="booking")
    parts_spend=sum(float(p.paid_amount or 0) for p in paid_payments if p.entity_type=="order")
    previous_payments=sum(float(p.paid_amount or 0) for p in paid_payments)
    def payment_row(p):
        return {"id":p.id,"reference":p.payment_ref,"entity_type":p.entity_type,"entity_id":p.entity_id,
                "amount":float(p.paid_amount if p.status=="paid" else p.amount),"status":p.status,
                "gateway":p.gateway,"is_test_mode":p.is_test_mode,
                "created_at":p.created_at.isoformat() if p.created_at else None}

    primary_v = vehicles[0] if vehicles else None
    health = calculate_health_score(primary_v.id) if primary_v else {"overall_score": None, "breakdown": []}
    preds = compute_predictions(primary_v.id) if primary_v else []
    upcoming = [p for p in preds if p["status"] in ("red", "yellow")]
    rec_parts = recommend_parts_for_components(primary_v, [p["component"] for p in upcoming], limit=4) if primary_v else []

    reminders = []
    cutoff = (datetime.now(timezone.utc).date() + timedelta(days=30)).isoformat()
    for v in vehicles:
        if v.insurance_expiry and v.insurance_expiry <= cutoff:
            reminders.append({"type": "Insurance", "vehicle": f"{v.brand} {v.model} ({v.reg_number})", "date": v.insurance_expiry, "expiry_date": v.insurance_expiry, "expired": v.insurance_expiry < datetime.now(timezone.utc).date().isoformat()})
        if v.puc_expiry and v.puc_expiry <= cutoff:
            reminders.append({"type": "PUC", "vehicle": f"{v.brand} {v.model} ({v.reg_number})", "date": v.puc_expiry, "expiry_date": v.puc_expiry, "expired": v.puc_expiry < datetime.now(timezone.utc).date().isoformat()})

    from services.rewards_service import wallet
    return jsonify({
        "success": True,
        "data": {
            "user": u.to_dict(), "customer": u.to_dict(), "rewards": wallet(uid),
            "counts": {"vehicles": len(vehicles), "active_bookings": len(active_bookings), "active_orders": len(active_orders), "pending_payments": round(pending_payments, 2), "previous_payments": round(previous_payments,2), "open_tickets": sum(t.status.lower() not in ("closed", "resolved") for t in tickets)},
            "expenditure": {"service_total": round(svc_spend,2), "parts_total": round(parts_spend,2)},
            "vehicle_health": [{"vehicle_id": v.id, "vehicle_name": f"{v.brand} {v.model}", "name": f"{v.brand} {v.model}", "reg_number": v.reg_number, "odometer": v.current_odometer or 0,
                  "score": (vh := calculate_health_score(v.id))["overall_score"], "overdue_count": vh["status_counts"].get("red",0), "due_soon_count": vh["status_counts"].get("yellow",0), "color": "#16845b" if (vh["overall_score"] or 0) >= 70 else "#b45309"} for v in vehicles],
            "active_bookings": [{"id": b.id, "booking_code": b.booking_code, "garage_name": b.garage.name if b.garage else "", "status": b.status, "scheduled_date": b.scheduled_date,"time_slot": b.time_slot,"progress_pct": round((SERVICE_STAGES.index(b.status)+1)*100/len(SERVICE_STAGES)) if b.status in SERVICE_STAGES else 0,"final_amount": float(b.final_amount or b.estimated_amount or 0),"payment_status": b.payment_status} for b in active_bookings],
            "active_towing": [{"id": t.id, "towing_code":t.towing_code,"current_status":t.status,"emergency_type":t.emergency_type,"garage_name":t.garage.name if t.garage else ""} for t in towing if t.status not in ("Towing completed","Cancelled or unavailable")],
            "vehicles": [v.to_dict() for v in vehicles],
            "active_bookings_count": len(active_bookings),
            "active_orders_count": len(active_orders),
            "pending_payments": round(pending_payments, 2),
            "previous_payments": round(previous_payments,2),
            "payment_history":[payment_row(p) for p in paid_payments[:8]],
            "pending_payment_attempts":[payment_row(p) for p in pending_refs.values()],
            "total_service_spend": round(svc_spend, 2),
            "total_parts_spend": round(parts_spend, 2),
            "health_summary": health,
            "upcoming_maintenance": [{**p, "vehicle_name": f"{primary_v.brand} {primary_v.model}", "action": p["explanation"]} for p in upcoming[:4]],
            "recommended_parts": rec_parts,
            "expiry_reminders": reminders,
            "recent_bookings": [{
                "id": b.id, "booking_code": b.booking_code, "vehicle_number": b.vehicle_number,
                "status": b.status, "scheduled_date": b.scheduled_date, "amount": float(b.final_amount or b.estimated_amount or 0),
            } for b in bookings[:5]],
            "recent_orders": [{
                "id": o.id, "order_number": o.order_number, "order_status": o.order_status,
                "total_amount": float(o.total_amount),
            } for o in orders[:5]],
            "towing_requests": [{
                "id": t.id, "towing_code": t.towing_code, "status": t.status, "emergency_type": t.emergency_type,
            } for t in towing[:4]],
            "notifications": [{"id": n.id, "title": n.title, "message": n.message, "is_read": n.is_read} for n in notifs],
            "recent_invoices": [{"id": i.id, "invoice_number": i.invoice_number, "total_amount": float(i.total_amount), "entity_type": i.entity_type, "payment_status": "Paid"} for i in invoices],
            "support_tickets": [{"id": t.id, "subject": t.subject, "status": t.status} for t in tickets],
        },
    })


@garage_bp.route("/api/vehicle-specs", methods=["GET"])
def api_vehicle_specs():
    rows = VehicleSpecification.query.order_by(VehicleSpecification.brand, VehicleSpecification.model).all()
    return jsonify({"success": True, "data": [{
        "id": r.id, "brand": r.brand, "model": r.model, "variant": r.variant,
        "fuel_type": r.fuel_type, "transmission_type": r.transmission_type,
        "engine_cc": r.engine_cc, "battery_kwh": r.battery_kwh,
        "year_from": r.year_from, "year_to": r.year_to, "is_ev": bool(r.is_ev),
    } for r in rows]})


@garage_bp.route("/api/vehicles", methods=["GET"])
@login_required
def api_list_vehicles():
    rows = Vehicle.query.filter_by(user_id=session["user_id"], is_active=True).order_by(
        Vehicle.is_primary.desc(), Vehicle.created_at.desc()
    ).all()
    return jsonify({"success": True, "data": [v.to_dict() for v in rows]})


@garage_bp.route("/api/vehicles", methods=["POST"])
@login_required
def api_add_vehicle():
    data = request.get_json() or {}
    user = db.session.get(User, session["user_id"])

    owner_name = sanitize(data.get("owner_name", user.name))
    owner_phone = sanitize(data.get("owner_phone", user.phone or ""))
    owner_email = sanitize(data.get("owner_email", user.email))
    reg_number = sanitize(data.get("reg_number", "")).upper().replace(" ", "")
    brand = sanitize(data.get("brand", ""))
    model = sanitize(data.get("model", ""))
    mfg_year = data.get("mfg_year") or data.get("year")

    if not brand or not model or not mfg_year or not reg_number:
        return jsonify({"success": False, "message": "Brand, model, manufacturing year, and registration number are required"}), 400
    if not validate_reg_number(reg_number):
        return jsonify({"success": False, "message": "Enter a valid vehicle registration number (e.g. TS09EX4512)"}), 400
    if owner_phone and not validate_phone(owner_phone):
        return jsonify({"success": False, "message": "Invalid owner mobile number"}), 400
    if owner_email and not validate_email(owner_email):
        return jsonify({"success": False, "message": "Invalid owner email address"}), 400

    existing_count = Vehicle.query.filter_by(user_id=user.id, is_active=True).count()
    is_primary = bool(data.get("is_primary", existing_count == 0))
    if is_primary:
        Vehicle.query.filter_by(user_id=user.id).update({"is_primary": False})

    v = Vehicle(
        user_id=user.id, owner_name=owner_name, owner_phone=owner_phone, owner_email=owner_email,
        billing_address=sanitize(data.get("billing_address", user.address or "")),
        reg_number=reg_number, brand=brand, model=model, variant=sanitize(data.get("variant", "")),
        mfg_year=int(mfg_year), reg_year=int(data["reg_year"]) if data.get("reg_year") else int(mfg_year),
        color=sanitize(data.get("color", "")), fuel_type=sanitize(data.get("fuel_type", "petrol")).lower(),
        transmission_type=sanitize(data.get("transmission_type", "manual")).lower(),
        engine_cc=int(data["engine_cc"]) if data.get("engine_cc") else None,
        current_odometer=max(0, int(data.get("current_odometer") or 0)),
        driving_frequency=sanitize(data.get("driving_frequency", "moderate")).lower(),
        purchase_date=sanitize(data.get("purchase_date", "")) or None,
        last_service_date=sanitize(data.get("last_service_date", "")) or None,
        last_service_odometer=max(0, int(data.get("last_service_odometer") or 0)),
        next_scheduled_service_date=sanitize(data.get("next_scheduled_service_date", "")) or None,
        next_scheduled_service_km=int(data["next_scheduled_service_km"]) if data.get("next_scheduled_service_km") else None,
        insurance_provider=sanitize(data.get("insurance_provider", "")) or None,
        insurance_policy_no=sanitize(data.get("insurance_policy_no", "")) or None,
        insurance_expiry=sanitize(data.get("insurance_expiry", "")) or None,
        puc_number=sanitize(data.get("puc_number", "")) or None,
        puc_expiry=sanitize(data.get("puc_expiry", "")) or None,
        warranty_info=sanitize(data.get("warranty_info", "")) or None,
        warranty_expiry=sanitize(data.get("warranty_expiry", "")) or None,
        preferred_garage_id=int(data["preferred_garage_id"]) if data.get("preferred_garage_id") else None,
        is_primary=is_primary,
    )
    db.session.add(v)
    db.session.commit()
    log_audit("vehicle_added", "vehicle", v.id, {"reg_number": reg_number})
    return jsonify({"success": True, "message": f"{brand} {model} ({reg_number}) added to My Garage!", "data": v.to_dict()}), 201


@garage_bp.route("/api/vehicles/<int:vid>", methods=["GET"])
@login_required
def api_get_vehicle(vid):
    v = _check_vehicle_owner(vid)
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    return jsonify({"success": True, "data": v.to_dict()})


@garage_bp.route("/api/vehicles/<int:vid>", methods=["PUT"])
@login_required
def api_update_vehicle(vid):
    v = _check_vehicle_owner(vid)
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    data = request.get_json() or {}
    for fld in (
        "owner_name", "owner_phone", "owner_email", "billing_address", "brand", "model",
        "variant", "color", "fuel_type", "transmission_type", "driving_frequency",
        "purchase_date", "last_service_date", "next_scheduled_service_date",
        "insurance_provider", "insurance_policy_no", "insurance_expiry",
        "puc_number", "puc_expiry", "warranty_info", "warranty_expiry",
    ):
        if fld in data:
            setattr(v, fld, sanitize(data[fld]) or None)
    if "current_odometer" in data:
        v.current_odometer = max(0, int(data["current_odometer"] or 0))
    if "last_service_odometer" in data:v.last_service_odometer=max(0,int(data["last_service_odometer"] or 0))
    if v.last_service_odometer and v.last_service_odometer>v.current_odometer:
        db.session.rollback();return jsonify(success=False,message="Last service odometer cannot exceed current odometer"),400
    if "mfg_year" in data and data["mfg_year"]:
        v.mfg_year = int(data["mfg_year"])
    if data.get("is_primary"):
        Vehicle.query.filter_by(user_id=session["user_id"]).update({"is_primary": False})
        v.is_primary = True
    db.session.commit()
    return jsonify({"success": True, "message": "Vehicle updated", "data": v.to_dict()})


@garage_bp.route("/api/vehicles/<int:vid>/odometer", methods=["POST"])
@login_required
def api_update_odometer(vid):
    v = _check_vehicle_owner(vid)
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    data = request.get_json() or {}
    new_odo = int(data.get("current_odometer") or 0)
    if new_odo < v.current_odometer:
        return jsonify({"success": False, "message": "New odometer cannot be less than current reading"}), 400
    v.current_odometer = new_odo
    db.session.commit()
    return jsonify({"success": True, "message": "Odometer updated", "data": v.to_dict()})


@garage_bp.route("/api/vehicles/<int:vid>/primary", methods=["POST"])
@login_required
def api_set_primary_vehicle(vid):
    v = _check_vehicle_owner(vid)
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    Vehicle.query.filter_by(user_id=session["user_id"]).update({"is_primary": False})
    v.is_primary = True
    db.session.commit()
    return jsonify({"success": True, "message": f"{v.brand} {v.model} set as primary vehicle"})


@garage_bp.route("/api/vehicles/<int:vid>/photo", methods=["POST"])
@login_required
def api_vehicle_photo(vid):
    v = _check_vehicle_owner(vid)
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    try:
        rel = save_public_image(request.files.get("photo"), subdir="vehicles", max_mb=6)
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400
    v.photo_path = f"/{rel}"
    db.session.commit()
    return jsonify({"success": True, "photo_url": v.photo_path})


@garage_bp.route("/api/vehicles/<int:vid>", methods=["DELETE"])
@login_required
def api_delete_vehicle(vid):
    v = _check_vehicle_owner(vid)
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    v.is_active = False
    db.session.commit()
    return jsonify({"success": True, "message": "Vehicle removed from My Garage"})


@garage_bp.route("/api/vehicles/<int:vid>/profile", methods=["GET"])
@login_required
def api_digital_vehicle_profile(vid):
    v = _check_vehicle_owner(vid)
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    health = calculate_health_score(v.id)
    predictions = compute_predictions(v.id)
    records = MaintenanceRecord.query.filter_by(vehicle_id=v.id).order_by(MaintenanceRecord.service_date.desc()).all()
    bookings = ServiceBooking.query.filter_by(vehicle_id=v.id).order_by(ServiceBooking.created_at.desc()).all()
    damages = DamageDetectionReport.query.filter_by(vehicle_id=v.id).order_by(DamageDetectionReport.created_at.desc()).all()
    docs = VehicleDocument.query.filter_by(vehicle_id=v.id).order_by(VehicleDocument.created_at.desc()).all()
    total_maint = sum(float(r.cost or 0) for r in records) + sum(float(b.final_amount or 0) for b in bookings if b.payment_status == "Paid")
    return jsonify({
        "success": True,
        "data": {
            "vehicle": v.to_dict(),
            "preferred_garage": v.preferred_garage.to_dict() if v.preferred_garage else None,
            "health": health,
            "upcoming_maintenance": [p for p in predictions if p["status"] in ("red", "yellow")],
            "service_history_timeline": [r.to_dict() for r in records],
            "parts_replacement_history": [r.to_dict() for r in records if r.parts_replaced],
            "repair_history": [{
                "id": b.id, "booking_code": b.booking_code, "status": b.status,
                "scheduled_date": b.scheduled_date, "garage_name": b.garage.name if b.garage else None,
                "final_amount": float(b.final_amount or 0), "payment_status": b.payment_status,
            } for b in bookings],
            "damage_reports": [d.to_dict() for d in damages],
            "documents": [d.to_dict() for d in docs],
            "total_maintenance_expenditure": round(total_maint, 2),
        },
    })


@garage_bp.route("/api/vehicles/<int:vid>/maintenance-report/pdf", methods=["GET"])
@login_required
def api_download_vehicle_maintenance_pdf(vid):
    v = _check_vehicle_owner(vid)
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    health = calculate_health_score(v.id)
    predictions = compute_predictions(v.id)
    records = MaintenanceRecord.query.filter_by(vehicle_id=v.id).order_by(MaintenanceRecord.service_date.desc()).all()
    buf = build_vehicle_maintenance_pdf(v, health, predictions, records)
    return send_file(buf, mimetype="application/pdf", download_name=f"AutoCare_Vehicle_Report_{v.reg_number}.pdf", as_attachment=True)


@garage_bp.route("/api/vehicles/<int:vid>/documents", methods=["GET"])
@login_required
def api_list_documents(vid):
    v = _check_vehicle_owner(vid)
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    docs = VehicleDocument.query.filter_by(vehicle_id=vid, user_id=session["user_id"]).order_by(VehicleDocument.created_at.desc()).all()
    return jsonify({"success": True, "data": [d.to_dict() for d in docs]})


@garage_bp.route("/api/vehicles/<int:vid>/documents", methods=["POST"])
@login_required
def api_upload_document(vid):
    v = _check_vehicle_owner(vid)
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    if "file" not in request.files:
        return jsonify({"success": False, "message": "No document file provided"}), 400
    doc_type = sanitize(request.form.get("doc_type", "rc")).lower()
    if doc_type not in ("rc", "insurance", "puc", "purchase_invoice", "warranty", "service_invoice"):
        return jsonify({"success": False, "message": "Invalid document category"}), 400
    f = request.files["file"]
    try:
        key, size, mime = save_private_document(f, session["user_id"])
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400

    doc = VehicleDocument(
        vehicle_id=vid, user_id=session["user_id"], doc_type=doc_type,
        title=sanitize(request.form.get("title", doc_type.upper())),
        storage_key=key, original_filename=f.filename, mime_type=mime, file_size=size,
        expiry_date=sanitize(request.form.get("expiry_date", "")) or None,
        notes=sanitize(request.form.get("notes", "")) or None,
    )
    db.session.add(doc)
    db.session.commit()
    return jsonify({"success": True, "message": "Document stored securely in private wallet", "data": doc.to_dict()}), 201


@garage_bp.route("/api/documents/<int:did>/download", methods=["GET"])
@login_required
def api_download_document(did):
    doc = VehicleDocument.query.filter_by(id=did, user_id=session["user_id"]).first()
    if not doc:
        return jsonify({"success": False, "message": "Document not found"}), 404
    abs_path = os.path.join(current_app.config["PRIVATE_STORAGE_DIR"], doc.storage_key)
    if not os.path.exists(abs_path):
        return jsonify({"success": False, "message": "Stored file missing"}), 404
    return send_file(abs_path, mimetype=doc.mime_type or "application/octet-stream", download_name=doc.original_filename, as_attachment=True)


@garage_bp.route("/api/documents/<int:did>", methods=["DELETE"])
@login_required
def api_delete_document(did):
    doc = VehicleDocument.query.filter_by(id=did, user_id=session["user_id"]).first()
    if not doc:
        return jsonify({"success": False, "message": "Document not found"}), 404
    abs_path = os.path.join(current_app.config["PRIVATE_STORAGE_DIR"], doc.storage_key)
    if os.path.exists(abs_path):
        os.remove(abs_path)
    db.session.delete(doc)
    db.session.commit()
    return jsonify({"success": True, "message": "Document deleted"})
