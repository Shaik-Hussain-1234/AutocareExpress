import json
from datetime import datetime, timezone
from decimal import Decimal
from flask import Blueprint, Response, jsonify, request, session
from auth_utils import generate_code, log_audit, login_required, sanitize
from extensions import db
from models import (
    AppointmentSlot,
    CustomerApproval,
    Garage,
    RepairQuotation,
    SERVICE_STAGES,
    ServiceBooking,
    ServiceBookingItem,
    ServiceCatalog,
    ServiceStatusHistory,
    Vehicle,
)
from services.notification_service import notify_user
from services.storage_service import save_public_image

bookings_bp = Blueprint("bookings", __name__)


def _serialize_booking(b: ServiceBooking) -> dict:
    try:
        idx = SERVICE_STAGES.index(b.status) + 1
        pct = int(round((idx / len(SERVICE_STAGES)) * 100))
    except ValueError:
        pct = 0
    return {
        "id": b.id,
        "booking_code": b.booking_code,
        "vehicle_id": b.vehicle_id,
        "vehicle_number": b.vehicle_number,
        "odometer": b.odometer,
        "garage_id": b.garage_id,
        "garage_name": b.garage.name if b.garage else None,
        "scheduled_date": b.scheduled_date,
        "time_slot": b.time_slot,
        "service_mode": b.service_mode,
        "status": b.status,
        "progress_pct": pct,
        "estimated_amount": float(b.estimated_amount or 0),
        "final_amount": float(b.final_amount or 0),
        "payment_status": b.payment_status,
        "items": [{"id": i.id, "service_name": i.service_name, "price": float(i.price)} for i in b.items],
        "status_history": [{
            "status": h.status, "notes": h.notes,
            "created_at": h.created_at.isoformat() if h.created_at else None,
        } for h in b.status_history],
        "quotations": [{
            "id": q.id, "status": q.status, "total_amount": float(q.total_amount),
            "items": [{"description": qi.description, "quantity": qi.quantity, "total": float(qi.total)} for qi in q.items],
        } for q in b.quotations],
    }


@bookings_bp.route("/api/services", methods=["GET"])
def api_services():
    rows = ServiceCatalog.query.filter_by(is_active=True).all()
    return jsonify({"success": True, "data": [s.to_dict() for s in rows]})


@bookings_bp.route("/api/garages/<int:gid>/slots", methods=["GET"])
def api_garage_slots(gid):
    dt = sanitize(request.args.get("date", ""))
    slots = AppointmentSlot.query.filter_by(garage_id=gid, slot_date=dt).all()
    return jsonify({"success": True, "data": [{
        "time_slot": s.slot_time,
        "remaining": max(0, s.max_capacity - s.booked_count),
        "is_available": s.booked_count < s.max_capacity,
    } for s in slots]})


@bookings_bp.route("/api/bookings", methods=["POST"])
@login_required
def api_create_booking():
    if request.content_type and "multipart/form-data" in request.content_type:
        data = dict(request.form)
        service_ids = request.form.getlist("service_ids") or ([request.form.get("service_id")] if request.form.get("service_id") else [])
        files = request.files.getlist("photos")
    else:
        data = request.get_json() or {}
        service_ids = data.get("service_ids") or ([data.get("service_id")] if data.get("service_id") else [])
        files = []

    service_ids = [int(sid) for sid in service_ids if sid]
    if not service_ids:
        return jsonify({"success": False, "message": "Select at least one service"}), 400

    sched_date = sanitize(str(data.get("scheduled_date", "")))
    time_slot = sanitize(str(data.get("time_slot", "09:00 AM"))) or "09:00 AM"
    if not sched_date:
        return jsonify({"success": False, "message": "Preferred appointment date is required"}), 400

    try:
        appt_dt = datetime.strptime(sched_date[:10], "%Y-%m-%d").date()
        if appt_dt < datetime.now(timezone.utc).date():
            return jsonify({"success": False, "message": "Appointment date cannot be in the past"}), 400
    except ValueError:
        return jsonify({"success": False, "message": "Invalid date format (YYYY-MM-DD)"}), 400

    uid = session["user_id"]
    vehicle_id = int(data["vehicle_id"]) if data.get("vehicle_id") else None
    vehicle_no = sanitize(str(data.get("vehicle_number", ""))).upper()
    odometer = int(data.get("odometer") or data.get("mileage") or 0)

    if vehicle_id:
        v = Vehicle.query.filter_by(id=vehicle_id, user_id=uid, is_active=True).first()
        if not v:
            return jsonify({"success": False, "message": "Selected vehicle not found"}), 404
        vehicle_no = v.reg_number
        if not odometer:
            odometer = v.current_odometer

    if not vehicle_no:
        return jsonify({"success": False, "message": "Vehicle registration number is required"}), 400

    garage_id = int(data["garage_id"]) if data.get("garage_id") else None
    garage = Garage.query.filter_by(id=garage_id, is_active=True).first() if garage_id else Garage.query.filter_by(is_active=True, is_available=True).first()
    if not garage:
        return jsonify({"success": False, "message": "No active garage found"}), 404

    service_mode = sanitize(str(data.get("service_mode", "garage_visit"))).lower()
    pickup_address = sanitize(str(data.get("pickup_address", "")))
    if service_mode == "pickup_drop" and not pickup_address:
        return jsonify({"success": False, "message": "Pickup address is required for Pickup & Drop"}), 400

    slot = AppointmentSlot.query.filter_by(garage_id=garage.id, slot_date=sched_date[:10], slot_time=time_slot).first()
    if slot and slot.booked_count >= slot.max_capacity:
        return jsonify({"success": False, "message": "Selected slot is fully booked. Please choose another slot."}), 409

    svcs = ServiceCatalog.query.filter(ServiceCatalog.id.in_(service_ids)).all()
    if not svcs:
        return jsonify({"success": False, "message": "Selected services not found"}), 404

    est_total = sum(Decimal(str(s.base_price)) for s in svcs)
    photo_paths = []
    for f in files[:4]:
        if f and f.filename:
            try:
                photo_paths.append("/" + save_public_image(f, subdir="bookings", max_mb=6))
            except ValueError as exc:
                return jsonify({"success": False, "message": str(exc)}), 400

    bcode = generate_code("BK")
    b = ServiceBooking(
        booking_code=bcode, user_id=uid, vehicle_id=vehicle_id, vehicle_number=vehicle_no,
        odometer=odometer, garage_id=garage.id, scheduled_date=sched_date[:10],
        time_slot=time_slot, service_mode=service_mode, pickup_address=pickup_address,
        notes=sanitize(str(data.get("notes", ""))), photos_json=json.dumps(photo_paths),
        status="Booking submitted", estimated_amount=est_total, final_amount=est_total,
    )
    db.session.add(b)
    db.session.flush()
    for s in svcs:
        db.session.add(ServiceBookingItem(booking_id=b.id, service_id=s.id, service_name=s.name, price=s.base_price, tax_rate=s.tax_rate))
    db.session.add(ServiceStatusHistory(booking_id=b.id, status="Booking submitted", notes="Booking created by customer", updated_by_user_id=uid))
    if slot:
        slot.booked_count += 1
    db.session.commit()

    notify_user(uid, f"Booking {bcode} submitted to {garage.name} for {b.scheduled_date}, {b.time_slot}. Awaiting mechanic confirmation.", "booking", "Booking Submitted", "/tracking")
    if garage.owner_user_id:
        notify_user(garage.owner_user_id, f"New booking {bcode}: {b.scheduled_date}, {b.time_slot}. Services: {', '.join(s.name for s in svcs)}. Open your dashboard to accept or reject.", "booking", "New Service Request", "/mechanic/dashboard")
    log_audit("booking_created", "booking", b.id, {"booking_code": bcode})
    return jsonify({"success": True, "message": f"Booking submitted! Code: {bcode}. Awaiting mechanic confirmation.", "data": _serialize_booking(b)}), 201


@bookings_bp.route("/api/bookings/my", methods=["GET"])
@login_required
def api_my_bookings():
    rows = ServiceBooking.query.filter_by(user_id=session["user_id"]).order_by(ServiceBooking.created_at.desc()).all()
    return jsonify({"success": True, "data": [_serialize_booking(b) for b in rows]})


@bookings_bp.route("/api/bookings/<int:bid>", methods=["GET"])
@login_required
def api_get_booking(bid):
    b = ServiceBooking.query.filter_by(id=bid, user_id=session["user_id"]).first()
    if not b:
        return jsonify({"success": False, "message": "Booking not found"}), 404
    return jsonify({"success": True, "data": _serialize_booking(b)})


@bookings_bp.route("/api/bookings/track/<code>", methods=["GET"])
@login_required
def api_track_booking(code):
    b = ServiceBooking.query.filter_by(booking_code=code.strip().upper(), user_id=session["user_id"]).first()
    if not b:
        return jsonify({"success": False, "message": "Booking not found"}), 404
    return jsonify({"success": True, "data": _serialize_booking(b)})


@bookings_bp.route("/api/bookings/<int:bid>/stream", methods=["GET"])
@login_required
def api_booking_stream(bid):
    b = ServiceBooking.query.filter_by(id=bid, user_id=session["user_id"]).first()
    if not b:
        return jsonify({"success": False, "message": "Booking not found"}), 404
    payload = json.dumps({"status": b.status, "updated_at": b.updated_at.isoformat() if b.updated_at else ""})
    return Response(f"data: {payload}\n\n", mimetype="text/event-stream")


@bookings_bp.route("/api/bookings/<int:bid>/reschedule", methods=["PUT"])
@login_required
def api_reschedule_booking(bid):
    b = ServiceBooking.query.filter_by(id=bid, user_id=session["user_id"]).first()
    if not b:
        return jsonify({"success": False, "message": "Booking not found"}), 404
    data = request.get_json() or {}
    if data.get("scheduled_date"):
        b.scheduled_date = sanitize(data["scheduled_date"])[:10]
    if data.get("time_slot"):
        b.time_slot = sanitize(data["time_slot"])
    db.session.commit()
    notify_user(b.user_id, f"Booking {b.booking_code} rescheduled to {b.scheduled_date}, {b.time_slot}.", "booking", "Booking Rescheduled", "/tracking")
    if b.garage and b.garage.owner_user_id:
        notify_user(b.garage.owner_user_id, f"Booking {b.booking_code} rescheduled to {b.scheduled_date}, {b.time_slot}.", "booking", "Booking Rescheduled", "/mechanic/dashboard")
    return jsonify({"success": True, "message": "Booking rescheduled", "data": _serialize_booking(b)})


@bookings_bp.route("/api/bookings/<int:bid>/cancel", methods=["POST"])
@login_required
def api_cancel_booking(bid):
    b = ServiceBooking.query.filter_by(id=bid, user_id=session["user_id"]).first()
    if not b:
        return jsonify({"success": False, "message": "Booking not found"}), 404
    if b.status == "Cancelled":
        return jsonify(success=True, message="Booking already cancelled")
    b.status = "Cancelled"
    db.session.add(ServiceStatusHistory(booking_id=b.id, status="Cancelled", notes="Cancelled by customer", updated_by_user_id=session["user_id"]))
    db.session.commit()
    notify_user(b.user_id, f"Booking {b.booking_code} cancelled.", "booking", "Booking Cancelled", "/tracking")
    if b.garage and b.garage.owner_user_id:
        notify_user(b.garage.owner_user_id, f"Booking {b.booking_code} cancelled by customer.", "booking", "Booking Cancelled", "/mechanic/dashboard")
    return jsonify({"success": True, "message": "Booking cancelled"})


@bookings_bp.route("/api/quotations/<int:qid>/respond", methods=["POST"])
@login_required
def api_respond_quotation(qid):
    q = db.session.get(RepairQuotation, qid)
    if not q:
        return jsonify({"success": False, "message": "Quotation not found"}), 404
    b = ServiceBooking.query.filter_by(id=q.booking_id, user_id=session["user_id"]).first()
    if not b:
        return jsonify({"success": False, "message": "Access denied"}), 403
    data = request.get_json() or {}
    decision = sanitize(data.get("decision", "")).lower()
    if decision not in ("approved", "rejected"):
        return jsonify({"success": False, "message": "Decision must be approved or rejected"}), 400
    q.status = decision
    db.session.add(CustomerApproval(
        quotation_id=q.id, user_id=session["user_id"], decision=decision,
        approved_amount=q.total_amount if decision == "approved" else Decimal("0.00"),
        rejection_reason=sanitize(data.get("reason", "")),
    ))
    if decision == "approved":
        b.final_amount = q.total_amount
        b.status = "Repair approved"
        db.session.add(ServiceStatusHistory(booking_id=b.id, status="Repair approved", notes="Customer approved quotation", updated_by_user_id=session["user_id"]))
    db.session.commit()
    if b.garage and b.garage.owner_user_id:
        notify_user(b.garage.owner_user_id, f"Quotation for {b.booking_code} was {decision}.", "booking", "Quotation Response", "/mechanic/dashboard")
    return jsonify({"success": True, "message": f"Quotation {decision}"})
