import json
from datetime import datetime, timezone
from decimal import Decimal
from flask import Blueprint, jsonify, request, session
from auth_utils import generate_code, log_audit, login_required, role_required, sanitize
from extensions import db
from models import (
    Garage,
    ServiceBooking,
    ServiceStatusHistory,
    TowingLocationUpdate,
    TowingRequest,
    TowingStatusHistory,
    Vehicle,
)
from services.geo_service import get_road_route, haversine_km
from services.notification_service import notify_user
from services.storage_service import save_public_image

towing_bp = Blueprint("towing", __name__)


def _serialize_towing(t: TowingRequest) -> dict:
    return {
        "id": t.id, "towing_code": t.towing_code, "vehicle_id": t.vehicle_id,
        "destination_garage_id": t.destination_garage_id,
        "destination_garage_name": t.garage.name if t.garage else None,
        "emergency_type": t.emergency_type, "pickup_address": t.pickup_address,
        "estimated_charge": float(t.estimated_charge or 0),
        "final_charge": float(t.final_charge or 0),
        "eta_mins": t.eta_mins, "status": t.status,
        "assigned_operator_name": t.assigned_operator_name,
        "assigned_operator_phone": t.assigned_operator_phone,
        "last_reported_location": t.last_reported_location,
        "linked_booking_id": t.linked_booking_id,
        "payment_status": t.payment_status,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }


@towing_bp.route("/api/towing/providers", methods=["GET"])
def api_towing_providers():
    lat = request.args.get("lat", type=float)
    lng = request.args.get("lng", type=float)
    garages = Garage.query.filter_by(is_active=True, offers_towing=True, is_available=True).all()
    out = []
    for g in garages:
        d = g.to_dict()
        if lat is not None and lng is not None and g.lat is not None and g.lng is not None:
            route = get_road_route(g.lat, g.lng, lat, lng)
            d["distance_km"] = route["distance_km"]
            d["eta_mins"] = route["duration_mins"]
            d["estimated_towing_charge"] = round(float(g.towing_base_charge or 500) + route["distance_km"] * float(g.towing_per_km_charge or 35), 2)
        out.append(d)
    if lat is not None and lng is not None:
        out.sort(key=lambda x: x.get("distance_km") or 9999)
    return jsonify({"success": True, "data": out})


@towing_bp.route("/api/towing/requests", methods=["POST"])
@login_required
def api_create_towing_request():
    if request.content_type and "multipart/form-data" in request.content_type:
        data = dict(request.form)
        files = request.files.getlist("photos")
    else:
        data = request.get_json() or {}
        files = []

    emergency_type = sanitize(str(data.get("emergency_type", "")))
    pickup_address = sanitize(str(data.get("pickup_address", "")))
    garage_id = int(data["destination_garage_id"]) if data.get("destination_garage_id") else None
    vehicle_id = int(data["vehicle_id"]) if data.get("vehicle_id") else None

    if not emergency_type or not pickup_address:
        return jsonify({"success": False, "message": "Emergency category and pickup location are required"}), 400
    garage = Garage.query.filter_by(id=garage_id, is_active=True, offers_towing=True).first() if garage_id else None
    if not garage:
        return jsonify({"success": False, "message": "No valid towing-enabled service centre selected."}), 400

    if vehicle_id:
        v = Vehicle.query.filter_by(id=vehicle_id, user_id=session["user_id"], is_active=True).first()
        if not v:
            return jsonify({"success": False, "message": "Selected vehicle not found"}), 404

    plat = float(data["pickup_lat"]) if data.get("pickup_lat") else None
    plng = float(data["pickup_lng"]) if data.get("pickup_lng") else None
    dist_km, eta_mins = None, None
    est_charge = Decimal(garage.towing_base_charge or Decimal("500.00"))
    if plat is not None and plng is not None and garage.lat is not None and garage.lng is not None:
        route = get_road_route(garage.lat, garage.lng, plat, plng)
        dist_km, eta_mins = route["distance_km"], route["duration_mins"]
        est_charge = (Decimal(garage.towing_base_charge or 500) + Decimal(str(dist_km)) * Decimal(garage.towing_per_km_charge or 35)).quantize(Decimal("0.01"))

    photo_paths = []
    for f in files[:4]:
        if f and f.filename:
            photo_paths.append("/" + save_public_image(f, subdir="towing", max_mb=6))

    tcode = generate_code("TOW")
    treq = TowingRequest(
        towing_code=tcode, user_id=session["user_id"], vehicle_id=vehicle_id,
        destination_garage_id=garage.id, emergency_type=emergency_type,
        pickup_address=pickup_address, pickup_lat=plat, pickup_lng=plng,
        distance_km=dist_km, eta_mins=eta_mins, estimated_charge=est_charge, final_charge=est_charge,
        photos_json=json.dumps(photo_paths), notes=sanitize(str(data.get("notes", ""))),
        status="Awaiting acceptance",
    )
    db.session.add(treq)
    db.session.flush()
    db.session.add(TowingStatusHistory(towing_request_id=treq.id, status="Request submitted", notes="Submitted by customer"))
    db.session.add(TowingStatusHistory(towing_request_id=treq.id, status="Awaiting acceptance", notes=f"Sent to {garage.name}"))
    db.session.commit()
    if garage.owner_user_id:
        notify_user(garage.owner_user_id, f"Emergency towing request {tcode} at {pickup_address}.", "towing", "Emergency Towing Request", "/mechanic/dashboard")
    return jsonify({"success": True, "message": f"Towing request {tcode} submitted", "data": _serialize_towing(treq)}), 201


@towing_bp.route("/api/towing/my", methods=["GET"])
@login_required
def api_my_towing():
    rows = TowingRequest.query.filter_by(user_id=session["user_id"]).order_by(TowingRequest.created_at.desc()).all()
    return jsonify({"success": True, "data": [_serialize_towing(t) for t in rows]})


@towing_bp.route("/api/towing/requests/<int:tid>", methods=["GET"])
@login_required
def api_get_towing(tid):
    t = TowingRequest.query.filter_by(id=tid, user_id=session["user_id"]).first()
    if not t:
        return jsonify({"success": False, "message": "Towing request not found"}), 404
    return jsonify({"success": True, "data": _serialize_towing(t)})


@towing_bp.route("/api/towing/requests/<int:tid>/cancel", methods=["POST"])
@login_required
def api_cancel_towing(tid):
    t = TowingRequest.query.filter_by(id=tid, user_id=session["user_id"]).first()
    if not t:
        return jsonify({"success": False, "message": "Towing request not found"}), 404
    t.status = "Cancelled or unavailable"
    db.session.add(TowingStatusHistory(towing_request_id=t.id, status="Cancelled or unavailable", notes="Cancelled by customer"))
    db.session.commit()
    return jsonify({"success": True, "message": "Towing request cancelled"})


@towing_bp.route("/api/mechanic/towing/<int:tid>/accept", methods=["POST"])
@role_required("mechanic")
def api_mechanic_accept_towing(tid):
    g = Garage.query.filter_by(owner_user_id=session["user_id"]).first()
    t = TowingRequest.query.filter_by(id=tid, destination_garage_id=g.id if g else -1).first()
    if not t:
        return jsonify({"success": False, "message": "Towing request not found"}), 404
    data = request.get_json() or {}
    t.status = "Towing request accepted"
    t.assigned_operator_name = sanitize(data.get("operator_name", "Garage Tow Operator"))
    t.assigned_operator_phone = sanitize(data.get("operator_phone", g.phone or ""))
    db.session.add(TowingStatusHistory(towing_request_id=t.id, status="Towing request accepted", notes=f"Operator: {t.assigned_operator_name}"))
    db.session.commit()
    notify_user(t.user_id, f"Towing request {t.towing_code} accepted by {g.name}.", "towing", "Towing Accepted", "/roadside")
    return jsonify({"success": True, "message": "Towing request accepted", "data": _serialize_towing(t)})


@towing_bp.route("/api/mechanic/towing/<int:tid>/reject", methods=["POST"])
@role_required("mechanic")
def api_mechanic_reject_towing(tid):
    g = Garage.query.filter_by(owner_user_id=session["user_id"]).first()
    t = TowingRequest.query.filter_by(id=tid, destination_garage_id=g.id if g else -1).first()
    if not t:
        return jsonify({"success": False, "message": "Towing request not found"}), 404
    t.status = "Cancelled or unavailable"
    db.session.add(TowingStatusHistory(towing_request_id=t.id, status="Cancelled or unavailable", notes="Rejected by garage"))
    db.session.commit()
    return jsonify({"success": True, "message": "Towing request rejected"})


@towing_bp.route("/api/mechanic/towing/<int:tid>/status", methods=["PUT"])
@role_required("mechanic")
def api_mechanic_update_towing_status(tid):
    g = Garage.query.filter_by(owner_user_id=session["user_id"]).first()
    t = TowingRequest.query.filter_by(id=tid, destination_garage_id=g.id if g else -1).first()
    if not t:
        return jsonify({"success": False, "message": "Towing request not found"}), 404
    data = request.get_json() or {}
    new_status = sanitize(data.get("status", ""))
    if not new_status:
        return jsonify({"success": False, "message": "Status is required"}), 400
    t.status = new_status
    db.session.add(TowingStatusHistory(towing_request_id=t.id, status=new_status, notes=sanitize(data.get("notes", ""))))

    # Auto-create linked inspection & repair booking when delivered to garage
    if new_status in ("Vehicle delivered to garage", "Towing completed") and not t.linked_booking_id:
        veh = db.session.get(Vehicle, t.vehicle_id) if t.vehicle_id else None
        b = ServiceBooking(
            booking_code=generate_code("BK"),
            user_id=t.user_id,
            vehicle_id=t.vehicle_id,
            vehicle_number=veh.reg_number if veh else "TOW-VEHICLE",
            garage_id=g.id,
            scheduled_date=datetime.now(timezone.utc).date().isoformat(),
            time_slot="Emergency",
            service_mode="towing_delivery",
            notes=f"Linked from towing {t.towing_code}: {t.emergency_type}",
            status="Vehicle received at garage",
            towing_request_id=t.id,
        )
        db.session.add(b)
        db.session.flush()
        db.session.add(ServiceStatusHistory(booking_id=b.id, status="Vehicle received at garage", notes=f"Delivered via towing {t.towing_code}"))
        t.linked_booking_id = b.id

    db.session.commit()
    notify_user(t.user_id, f"Towing {t.towing_code} status: {new_status}", "towing", "Towing Update", "/roadside")
    return jsonify({"success": True, "message": "Towing status updated", "data": _serialize_towing(t)})


@towing_bp.route("/api/mechanic/towing/<int:tid>/location", methods=["POST"])
@role_required("mechanic")
def api_mechanic_towing_location(tid):
    g = Garage.query.filter_by(owner_user_id=session["user_id"]).first()
    t = TowingRequest.query.filter_by(id=tid, destination_garage_id=g.id if g else -1).first()
    if not t:
        return jsonify({"success": False, "message": "Towing request not found"}), 404
    data = request.get_json() or {}
    lat = float(data["lat"])
    lng = float(data["lng"])
    label = sanitize(data.get("label", f"{lat:.5f}, {lng:.5f}"))
    t.last_reported_location = label
    t.last_location_at = datetime.now(timezone.utc)
    db.session.add(TowingLocationUpdate(towing_request_id=t.id, lat=lat, lng=lng, label=label))
    db.session.commit()
    return jsonify({"success": True, "message": "Location updated"})
