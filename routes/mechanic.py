import json
from services.operations import clock, price
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from flask import Blueprint, jsonify, request, session
from auth_utils import generate_code, role_required, sanitize
from extensions import db
from models import GarageServicePrice, ServiceCatalog
from models import (
    Payment, ComponentHealthRecord,
    RepairPhotograph, MaintenanceRule, User, MechanicProfile, SERVICE_STAGES, AppointmentSlot,
    Garage,
    JobCard,
    MaintenanceRecord,
    QuotationItem,
    RepairQuotation,
    ServiceBooking,
    ServiceStatusHistory,
    TowingRequest,
    Vehicle,
    VehicleInspection,
)
from services.notification_service import notify_user

mechanic_bp = Blueprint("mechanic", __name__)


def _my_garage():
    return Garage.query.filter_by(owner_user_id=session["user_id"]).first()


@mechanic_bp.route("/api/mechanic/dashboard", methods=["GET"])
@role_required("mechanic")
def api_mechanic_dashboard():
    g = _my_garage()
    if not g:
        return jsonify({"success": True, "data": {"garage": None, "bookings": [], "towing": []}})
    bookings = ServiceBooking.query.filter_by(garage_id=g.id).order_by(ServiceBooking.created_at.desc()).all()
    towing = TowingRequest.query.filter_by(destination_garage_id=g.id).order_by(TowingRequest.created_at.desc()).all()
    from routes.bookings import _serialize_booking
    from routes.towing import _serialize_towing
    u = db.session.get(User, session["user_id"])
    mp = MechanicProfile.query.filter_by(user_id=u.id).first()
    earnings = sum(float(b.final_amount or 0) for b in bookings if b.payment_status == "Paid")
    stats = {
        "new_requests": sum(b.status == "Booking submitted" for b in bookings),
        "pending_inspections": sum(b.status in ("Booking confirmed","Initial inspection started") for b in bookings),
        "active_repairs": sum(b.status not in ("Booking submitted","Service completed","Cancelled","Rejected") for b in bookings),
        "completed_services": sum(b.status == "Service completed" for b in bookings),
        "active_towing": sum(t.status not in ("Towing completed","Cancelled or unavailable") for t in towing),
        "pending_approvals": sum(b.status == "Awaiting customer approval" for b in bookings),
        "total_earnings": round(earnings,2), "rating":g.rating_avg,
    }
    days = [(datetime.now(timezone.utc).date()-timedelta(days=i)).isoformat() for i in range(6,-1,-1)]
    cash={ (p.entity_type,p.entity_id):p.id for p in Payment.query.filter_by(merchant_user_id=u.id,status="pending_offline",gateway="offline").all() }
    records=[]
    for b in bookings:
        jc=b.job_card
        records.append({**_serialize_booking(b),"notes":b.notes,"pickup_address":b.pickup_address,"pending_cash_id":cash.get(("booking",b.id)),"customer_name":b.customer.name if b.customer else "Customer","customer_phone":b.customer.phone if b.customer else "",
            "odometer_at_booking":b.odometer,"estimated_price":float(b.estimated_amount or 0),
            "job_card": {"job_card_number":jc.job_card_number,"odometer_reading":jc.odometer_reading,"initial_condition":jc.initial_condition,"identified_issues":jc.identified_issues,"mechanic_notes":jc.mechanic_notes,
                "photos":[{"image_path":p.image_path,"stage":p.stage_type} for p in RepairPhotograph.query.filter_by(booking_id=b.id).all()]} if jc else None})
    tow_records=[{**_serialize_towing(t),"pending_cash_id":cash.get(("towing",t.id)),"current_status":t.status,"customer_name": db.session.get(User,t.user_id).name} for t in towing]
    prices = {r.service_id:float(r.custom_price) for r in GarageServicePrice.query.filter_by(garage_id=g.id)}
    catalogue = [dict(id=s.id,name=s.name,amount=prices.get(s.id,float(s.base_price))) for s in ServiceCatalog.query.filter_by(is_active=True)]
    return jsonify(success=True,data={"catalogue":catalogue,"garage":g.to_dict(),"mechanic":{"name":u.name},"verification_status":mp.verification_status if mp else "pending","stats":stats,"counts":stats,
        "total_earnings":round(earnings,2),"rating_avg":g.rating_avg,"review_count":getattr(g,"rating_count",0),"bookings":records,"towing":tow_records,"towing_requests":tow_records,
        "daily_stats":[{"date":day,"bookings":sum(b.created_at.date().isoformat()==day for b in bookings),"earnings":sum(float(b.final_amount or 0) for b in bookings if b.payment_status=="Paid" and b.updated_at.date().isoformat()==day)} for day in days]})


@mechanic_bp.route("/api/mechanic/garage", methods=["GET", "PUT"])
@role_required("mechanic")
def api_mechanic_garage():
    g = _my_garage()
    if request.method == "GET":
        return jsonify({"success": True, "data": g.to_dict() if g else None})
    data = request.get_json() or {}
    if not g:
        return jsonify(success=False,message="Garage not found"),404
    try:
        start = clock(data.get("opening_time", g.opening_time))
        end = clock(data.get("closing_time", g.closing_time))
        if end <= start:
            raise ValueError()
        data.update(opening_time=start.strftime("%I:%M %p"), closing_time=end.strftime("%I:%M %p"))
        for key in ("towing_base_charge","towing_per_km_charge"):
            if key in data:
                setattr(g,key,price(data[key]))
        rates = data.get("service_prices",{})
        if not isinstance(rates,dict):
            raise ValueError()
        for key,value in rates.items():
            service = ServiceCatalog.query.filter_by(id=int(key),is_active=True).first()
            if not service:
                raise ValueError()
            amount = price(value)
            row = GarageServicePrice.query.filter_by(garage_id=g.id,service_id=service.id).first()
            if row:
                row.custom_price = amount
            else:
                db.session.add(GarageServicePrice(garage_id=g.id,service_id=service.id,custom_price=amount))
    except ValueError:
        db.session.rollback()
        return jsonify(success=False,message="Choose same-day opening and closing hours and positive service and towing prices."),400
    if g:
        for fld in ("name", "address", "city", "state", "pincode", "phone", "opening_time", "closing_time"):
            if fld in data:
                setattr(g, fld, sanitize(data[fld]))
        if "offers_towing" in data:
            g.offers_towing = bool(data["offers_towing"])
        if "is_available" in data:
            g.is_available = bool(data["is_available"])
        db.session.commit()
    return jsonify({"success": True, "message": "Garage profile updated", "data": g.to_dict() if g else None})


@mechanic_bp.route("/api/mechanic/bookings/<int:bid>/accept", methods=["POST"])
@role_required("mechanic")
def api_mechanic_accept_booking(bid):
    g = _my_garage()
    b = ServiceBooking.query.filter_by(id=bid, garage_id=g.id if g else -1).first()
    if not b:
        return jsonify({"success": False, "message": "Booking not found"}), 404
    if b.status == "Booking confirmed":
        return jsonify(success=True, message="Booking already accepted")
    if b.status != "Booking submitted":
        return jsonify(success=False,message="Only submitted bookings can be accepted"), 409
    b.assigned_technician = sanitize((request.get_json(silent=True) or {}).get("technician_name", ""))
    b.status = "Booking confirmed"
    db.session.add(ServiceStatusHistory(booking_id=b.id, status="Booking confirmed", notes="Accepted by garage", updated_by_user_id=session["user_id"]))
    db.session.commit()
    notify_user(b.user_id, f"Your booking {b.booking_code} has been confirmed by {g.name}.", "booking", "Booking Confirmed", "/tracking")
    return jsonify({"success": True, "message": "Booking accepted"})


@mechanic_bp.route("/api/mechanic/bookings/<int:bid>/reject", methods=["POST"])
@role_required("mechanic")
def api_mechanic_reject_booking(bid):
    g = _my_garage()
    b = ServiceBooking.query.filter_by(id=bid, garage_id=g.id if g else -1).first()
    if not b:
        return jsonify({"success": False, "message": "Booking not found"}), 404
    if b.status == "Rejected":
        return jsonify(success=True, message="Booking already rejected")
    if b.status != "Booking submitted":
        return jsonify(success=False,message="Only submitted bookings can be rejected"), 409
    from routes.bookings import release_slot
    release_slot(b)
    b.status = "Rejected"
    db.session.add(ServiceStatusHistory(booking_id=b.id, status="Rejected", notes="Rejected by garage", updated_by_user_id=session["user_id"]))
    db.session.commit()
    notify_user(b.user_id, f"Booking {b.booking_code} declined by {g.name}.", "booking", "Booking Rejected", "/tracking")
    return jsonify({"success": True, "message": "Booking rejected"})


@mechanic_bp.route("/api/mechanic/bookings/<int:bid>/status", methods=["PUT"])
@role_required("mechanic")
def api_mechanic_update_status(bid):
    g = _my_garage()
    b = ServiceBooking.query.filter_by(id=bid, garage_id=g.id if g else -1).first()
    if not b:
        return jsonify({"success": False, "message": "Booking not found"}), 404
    data = request.get_json() or {}
    new_status = sanitize(data.get("status", ""))
    if new_status not in SERVICE_STAGES:
        return jsonify({"success": False, "message": "Invalid service stage"}), 400
    if b.status == new_status:
        return jsonify({"success": True, "message": "Status already current"})
    if b.status in ("Cancelled","Rejected","Service completed") or (b.status in SERVICE_STAGES and SERVICE_STAGES.index(new_status) < SERVICE_STAGES.index(b.status)):
        return jsonify(success=False,message="Invalid stage transition"), 409
    if new_status in ("Repair approved","Spare parts arranged","Repair in progress","Repair completed","Quality inspection","Final billing","Ready for pickup or delivery","Vehicle delivered","Service completed") and any(q.status=="pending" for q in b.quotations):
        return jsonify(success=False,message="Customer approval required before repair"), 409
    b.status = new_status
    db.session.add(ServiceStatusHistory(booking_id=b.id, status=new_status, notes=sanitize(data.get("notes", "")), updated_by_user_id=session["user_id"]))
    if new_status == "Service completed" and b.vehicle_id:
        v = db.session.get(Vehicle, b.vehicle_id)
        if v:
            v.last_service_date = datetime.now(timezone.utc).date().isoformat()
            v.last_service_odometer = max(v.last_service_odometer or 0, b.odometer or v.current_odometer or 0)
            db.session.add(MaintenanceRecord(
                vehicle_id=v.id, component="general", service_type="Garage Service",
                service_date=v.last_service_date, odometer_at_service=v.last_service_odometer,
                cost=b.final_amount or b.estimated_amount or 0, recorded_by_garage_id=g.id,
                notes=f"Completed via booking {b.booking_code}",
            ))
    from services.rewards_service import award_paid_completed
    awarded=award_paid_completed(b) if new_status=="Service completed" else 0
    db.session.commit()
    if awarded:notify_user(b.user_id,f"You earned {awarded} loyalty points for {b.booking_code}.","reward","Loyalty reward","/dashboard")
    notify_user(b.user_id, f"Booking {b.booking_code} status: {new_status}", "booking", new_status.title(), "/tracking", external=new_status in {"Inspection completed", "Ready for pickup or delivery", "Vehicle delivered", "Service completed"})
    return jsonify({"success": True, "message": "Status updated"})


@mechanic_bp.route("/api/mechanic/bookings/<int:bid>/job-card", methods=["POST"])
@role_required("mechanic")
def api_mechanic_job_card(bid):
    g = _my_garage()
    b = ServiceBooking.query.filter_by(id=bid, garage_id=g.id if g else -1).first()
    if not b:
        return jsonify({"success": False, "message": "Booking not found"}), 404
    data = request.get_json() or {}
    jc = JobCard.query.filter_by(booking_id=b.id).first()
    if not jc:
        jc = JobCard(job_card_number=generate_code("JC"), booking_id=b.id)
        db.session.add(jc)
    jc.odometer_reading = int(data.get("odometer_reading") or b.odometer or 0)
    jc.initial_condition = sanitize(data.get("initial_condition", ""))
    jc.identified_issues = sanitize(data.get("identified_issues", ""))
    jc.recommended_repairs = sanitize(data.get("recommended_repairs", ""))
    jc.mechanic_notes = sanitize(data.get("mechanic_notes", ""))
    b.status = "Inspection completed"
    db.session.add(ServiceStatusHistory(booking_id=b.id, status="Inspection completed", notes=f"Job card {jc.job_card_number} recorded", updated_by_user_id=session["user_id"]))
    db.session.commit()
    return jsonify({"success": True, "data": {"id": jc.id, "job_card_number": jc.job_card_number}}), 201


@mechanic_bp.route("/api/mechanic/bookings/<int:bid>/quotation", methods=["POST"])
@role_required("mechanic")
def api_mechanic_quotation(bid):
    g = _my_garage()
    b = ServiceBooking.query.filter_by(id=bid, garage_id=g.id if g else -1).first()
    if not b:
        return jsonify({"success": False, "message": "Booking not found"}), 404
    data = request.get_json() or {}
    items = data.get("items") or []
    if not items:
        return jsonify({"success": False, "message": "At least one quotation item is required"}), 400

    if b.status in ("Booking submitted","Rejected","Cancelled","Service completed","Awaiting customer approval") or Payment.query.filter_by(entity_type="booking",entity_id=b.id).filter(Payment.status.in_(("created","pending_offline","paid"))).first():
        return jsonify(success=False,message="Booking is not available for a new quotation"),409
    q = RepairQuotation(booking_id=b.id, notes=sanitize(data.get("notes", "")), status="pending")
    db.session.add(q)
    db.session.flush()
    sub = Decimal("0.00")
    tax = Decimal("0.00")
    for it in items:
        qty = max(1, int(it.get("quantity") or 1))
        up = Decimal(str(it.get("unit_price") or 0))
        gst = Decimal(str(it.get("gst_rate") or 18))
        if not up.is_finite() or not gst.is_finite() or up<0 or up>1000000 or not 0<=gst<=28 or qty>1000:
            db.session.rollback();return jsonify(success=False,message="Invalid quotation amount, quantity or GST"),400
        line_sub = up * qty
        line_tax = (line_sub * gst / Decimal("100")).quantize(Decimal("0.01"))
        line_tot = line_sub + line_tax
        sub += line_sub
        tax += line_tax
        db.session.add(QuotationItem(
            quotation_id=q.id, item_type=sanitize(it.get("item_type", "service")),
            description=sanitize(it.get("description", "Repair item")),
            quantity=qty, unit_price=up, gst_rate=gst, total=line_tot,
        ))
    q.subtotal = sub
    q.tax_amount = tax
    q.total_amount = sub + tax
    b.status = "Awaiting customer approval"
    db.session.add(ServiceStatusHistory(booking_id=b.id, status="Awaiting customer approval", notes="Repair quotation sent", updated_by_user_id=session["user_id"]))
    db.session.commit()
    notify_user(b.user_id, f"Repair quotation of ₹{q.total_amount:,.2f} received for {b.booking_code}.", "booking", "Quotation Approval Needed", "/tracking")
    return jsonify({"success": True, "data": {"id": q.id, "total_amount": float(q.total_amount)}}), 201


@mechanic_bp.route("/api/mechanic/vehicles/<int:vid>/component-health", methods=["POST"])
@role_required("mechanic")
def api_mechanic_update_component_health(vid):
    g = _my_garage()
    assigned = ServiceBooking.query.filter_by(vehicle_id=vid, garage_id=g.id if g else -1).filter(ServiceBooking.status.notin_(("Cancelled","Rejected","Booking submitted","Service completed"))).first()
    v = db.session.get(Vehicle, vid) if assigned else None
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    data = request.get_json() or {}
    comp = sanitize(data.get("component", "general"))
    status = sanitize(data.get("status", "green")).lower()
    if status not in ("green","yellow","red","grey") or not MaintenanceRule.query.filter_by(component=comp).first():
        return jsonify(success=False,message="Invalid component or condition"),400
    rec = ComponentHealthRecord.query.filter_by(vehicle_id=vid, component=comp).first()
    if not rec:
        rec = ComponentHealthRecord(vehicle_id=vid, component=comp)
        db.session.add(rec)
    rec.status = status
    rec.condition_note = sanitize(data.get("condition_note", ""))
    rec.last_inspection_date = datetime.now(timezone.utc).date().isoformat()
    db.session.commit()
    return jsonify({"success": True, "message": "Component health updated"})

@mechanic_bp.route("/api/mechanic/bookings/<int:bid>/photos", methods=["POST"])
@role_required("mechanic")
def api_repair_photo(bid):
    from services.storage_service import save_private_image
    g=_my_garage()
    b=ServiceBooking.query.filter_by(id=bid,garage_id=g.id if g else -1).first()
    if not b: return jsonify(success=False,message="Booking not found"),404
    stage=request.form.get("stage","before")
    if stage not in ("before","during","after"): return jsonify(success=False,message="Invalid photo stage"),400
    try: key=save_private_image(request.files.get("photo"), b.user_id, "repair")
    except ValueError as e: return jsonify(success=False,message=str(e)),400
    p=RepairPhotograph(booking_id=b.id,stage_type=stage,image_path=f"/api/private-image/{key}")
    db.session.add(p);db.session.commit()
    return jsonify(success=True,message="Repair photo saved"),201

@mechanic_bp.route("/api/mechanic/bookings/<int:bid>/inspect", methods=["POST"])
@role_required("mechanic")
def api_inspect_booking(bid):
    g=_my_garage()
    b=ServiceBooking.query.filter_by(id=bid,garage_id=g.id if g else -1).first()
    if not b or not b.vehicle_id: return jsonify(success=False,message="Booking with registered vehicle required"),404
    if b.status in ("Booking submitted","Cancelled","Rejected","Service completed"): return jsonify(success=False,message="Accept booking before inspection"),409
    data=request.get_json(silent=True) or {}
    components=data.get("components",[])
    if not isinstance(components,list) or not components: return jsonify(success=False,message="Select at least one component"),400
    allowed={r.component for r in MaintenanceRule.query.all()}
    for c in components:
        if c.get("component") not in allowed or c.get("status") not in ("green","yellow","red","grey"): return jsonify(success=False,message="Invalid inspection component"),400
    for c in components:
        rec=ComponentHealthRecord.query.filter_by(vehicle_id=b.vehicle_id,component=c["component"]).first()
        if not rec:
            rec=ComponentHealthRecord(vehicle_id=b.vehicle_id,component=c["component"]);db.session.add(rec)
        rec.status=c["status"];rec.condition_note=sanitize(c.get("condition","") + " " + c.get("action",""))[:255]
        rec.last_inspection_date=datetime.now(timezone.utc).date().isoformat()
        rec.assessment_source="Mechanic Inspection"
        if c.get("replaced"):rec.last_replacement_date=rec.last_inspection_date
    b.status="Inspection completed"
    db.session.add(ServiceStatusHistory(booking_id=b.id,status=b.status,notes="Component inspection recorded",updated_by_user_id=session["user_id"]))
    db.session.commit()
    notify_user(b.user_id,f"Inspection for {b.booking_code} is complete.","booking","Inspection complete","/tracking")
    return jsonify(success=True,message="Vehicle inspection saved")
