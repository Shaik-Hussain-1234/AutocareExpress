import json
from services.operations import within_hours
from datetime import datetime, timezone
from decimal import Decimal
from flask import Blueprint, Response, jsonify, request, session
from auth_utils import generate_code, log_audit, login_required, sanitize
from extensions import db
from models import (
    GarageServicePrice, AppointmentSlot,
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
from services.storage_service import save_private_image

bookings_bp = Blueprint("bookings", __name__)
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

def future_slot(day, slot):
    return datetime.strptime(day+" "+slot,"%Y-%m-%d %I:%M %p").replace(tzinfo=IST)>datetime.now(IST)

SLOTS = ("09:00 AM","11:00 AM","02:00 PM","04:00 PM")
CLOSED = ("Cancelled","Rejected","Service completed")

def _slot(garage_id, day, time):
    slot=AppointmentSlot.query.filter_by(garage_id=garage_id,slot_date=day,slot_time=time).first()
    if not slot:
        count=ServiceBooking.query.filter_by(garage_id=garage_id,scheduled_date=day,time_slot=time).filter(ServiceBooking.status.notin_(CLOSED)).count()
        slot=AppointmentSlot(garage_id=garage_id,slot_date=day,slot_time=time,max_capacity=3,booked_count=count)
        db.session.add(slot);db.session.flush()
    return slot

def reserve_slot(garage_id, day, time):
    slot=_slot(garage_id,day,time)
    return AppointmentSlot.query.filter(AppointmentSlot.id==slot.id,AppointmentSlot.booked_count<AppointmentSlot.max_capacity).update({AppointmentSlot.booked_count:AppointmentSlot.booked_count+1},synchronize_session=False)==1

def release_slot(b):
    AppointmentSlot.query.filter_by(garage_id=b.garage_id,slot_date=b.scheduled_date,slot_time=b.time_slot).filter(AppointmentSlot.booked_count>0).update({AppointmentSlot.booked_count:AppointmentSlot.booked_count-1},synchronize_session=False)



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
    try:
        if datetime.strptime(dt,"%Y-%m-%d").date()<datetime.now(IST).date(): raise ValueError()
    except ValueError:
        return jsonify(success=False,message="Choose a valid future date"),400
    garage = db.session.get(Garage,gid)
    if not garage:return jsonify(success=False,message="Garage not found"),404
    slots=[_slot(gid,dt,t) for t in SLOTS if within_hours(garage,t)]
    db.session.commit()
    return jsonify({"success": True, "data": [{
        "time_slot": s.slot_time,
        "remaining": max(0, s.max_capacity - s.booked_count),
        "is_available": s.booked_count < s.max_capacity,
    } for s in slots if future_slot(dt,s.slot_time)]})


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
        if appt_dt < datetime.now(IST).date():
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
    garage = Garage.query.filter_by(id=garage_id, is_active=True).first() if garage_id else None
    if not garage or not garage.is_available:
        return jsonify({"success": False, "message": "No active garage found"}), 404

    service_mode = sanitize(str(data.get("service_mode", "garage_visit"))).lower()
    pickup_address = sanitize(str(data.get("pickup_address", "")))
    if not within_hours(garage,time_slot) or time_slot not in SLOTS or not future_slot(sched_date[:10],time_slot) or service_mode not in ("garage_visit","pickup_drop") or odometer < 0:
        return jsonify(success=False,message="Invalid appointment slot or service mode"),400
    if service_mode == "pickup_drop" and not pickup_address:
        return jsonify({"success": False, "message": "Pickup address is required for Pickup & Drop"}), 400

    existing=ServiceBooking.query.filter_by(user_id=uid,garage_id=garage.id,scheduled_date=sched_date[:10],time_slot=time_slot,vehicle_number=vehicle_no).filter(ServiceBooking.status.notin_(CLOSED)).first()
    if existing: return jsonify(success=False,message="This vehicle already has a booking in that slot"),409
    if not reserve_slot(garage.id,sched_date[:10],time_slot):
        return jsonify({"success": False, "message": "Selected slot is fully booked. Please choose another slot."}), 409

    svcs = ServiceCatalog.query.filter(ServiceCatalog.id.in_(service_ids),ServiceCatalog.is_active.is_(True)).all()
    if len(svcs) != len(set(service_ids)):
        return jsonify({"success": False, "message": "Selected services not found"}), 404

    prices = {r.service_id:r.custom_price for r in GarageServicePrice.query.filter_by(garage_id=garage.id,is_offered=True)}
    est_total = sum(prices.get(s.id,s.base_price) for s in svcs)
    if "expected_estimate" in data and str(data["expected_estimate"]) != f"{est_total:.2f}":
        db.session.rollback()
        return jsonify(success=False,message="Workshop prices changed. Refresh and review the new estimate."),409
    photo_paths = []
    for f in files[:4]:
        if f and f.filename:
            try:
                photo_paths.append("/api/private-image/" + save_private_image(f, uid, subdir="bookings", max_mb=6))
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
        db.session.add(ServiceBookingItem(booking_id=b.id, service_id=s.id, service_name=s.name, price=prices.get(s.id,s.base_price), tax_rate=s.tax_rate))
    db.session.add(ServiceStatusHistory(booking_id=b.id, status="Booking submitted", notes="Booking created by customer", updated_by_user_id=uid))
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
    from models import Payment
    if b.status not in ("Booking submitted","Booking confirmed") or b.payment_status=="Paid" or Payment.query.filter_by(entity_type="booking",entity_id=b.id).filter(Payment.status.in_(("created","pending_offline"))).first():
        return jsonify(success=False,message="This booking can no longer be rescheduled"),409
    data=request.get_json(silent=True) or {}
    day=str(data.get("scheduled_date",b.scheduled_date));time=str(data.get("time_slot",b.time_slot))
    try:
        if datetime.strptime(day,"%Y-%m-%d").date()<datetime.now(IST).date() or not within_hours(b.garage,time) or time not in SLOTS or not future_slot(day,time): raise ValueError()
    except ValueError: return jsonify(success=False,message="Invalid appointment date or time"),400
    if (day,time)!=(b.scheduled_date,b.time_slot):
        if ServiceBooking.query.filter_by(user_id=b.user_id,garage_id=b.garage_id,scheduled_date=day,time_slot=time,vehicle_number=b.vehicle_number).filter(ServiceBooking.status.notin_(CLOSED)).first():
            return jsonify(success=False,message="Duplicate appointment"),409
        if not reserve_slot(b.garage_id,day,time): return jsonify(success=False,message="Slot full"),409
        release_slot(b);b.scheduled_date=day;b.time_slot=time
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
    from models import Payment
    if b.status not in ("Booking submitted","Booking confirmed") or b.payment_status=="Paid" or Payment.query.filter_by(entity_type="booking",entity_id=b.id).filter(Payment.status.in_(("created","pending_offline"))).first():
        return jsonify(success=False,message="Contact the workshop to cancel this booking"),409
    release_slot(b)
    b.status = "Cancelled"
    b.payment_status = "Cancelled"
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
    if q.status != "pending" or b.payment_status == "Paid" or b.status in CLOSED:
        return jsonify(success=False,message="Quotation is no longer actionable"),409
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
