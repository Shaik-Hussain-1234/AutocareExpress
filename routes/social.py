import requests
from flask import Blueprint, current_app, jsonify, request, session
from auth_utils import login_required, sanitize
from extensions import db, limiter
from models import FavoriteGarage, Garage, Message, Notification, Product, Review, ServiceCatalog, SupportTicket, WarrantyRecord
from services.geo_service import haversine_km
from services.google_places_service import geocode_address, nearby_places
from services.osm_places_service import nearby_osm_places

social_bp = Blueprint("social", __name__)


@social_bp.route("/api/geocode/address", methods=["POST"])
@limiter.limit("30 per hour")
def api_address_geocode():
    data = request.get_json(silent=True)
    address = str(data.get("address", "")).strip() if isinstance(data, dict) else ""
    if not 3 <= len(address) <= 300:
        return jsonify(success=False, message="Enter a city, area, address or pincode."), 400
    try:
        result = geocode_address(address)
        if result and not result.get("partial_match"):
            return jsonify(success=True, data=result)
    except Exception:
        current_app.logger.warning("Google address geocoding unavailable.")
    # Existing OpenStreetMap provider; geocode only after explicit submission.
    try:
        response = requests.get("https://nominatim.openstreetmap.org/search",
            params={"q": address, "format": "jsonv2", "countrycodes": "in", "limit": 1, "addressdetails": 1},
            headers={"User-Agent": "AutoCareExpress/2.0"}, timeout=6)
        response.raise_for_status()
        rows = response.json()
        if rows:
            row = rows[0]
            addr = row.get("address", {})
            return jsonify(success=True, data={"label": address, "lat": float(row["lat"]),
                "lng": float(row["lon"]), "city": addr.get("city") or addr.get("town") or "",
                "pincode": addr.get("postcode", ""), "source": "osm_geocode"})
    except Exception:
        current_app.logger.warning("OSM address geocoding unavailable.")
    return jsonify(success=False, message="Address could not be located. Add city and pincode, or use GPS."), 422


@social_bp.route("/api/nearby-businesses", methods=["GET"])
@limiter.limit("60 per hour")
def api_nearby_businesses():
    lat = request.args.get("lat", type=float)
    lng = request.args.get("lng", type=float)
    radius = request.args.get("radius", 10, type=float)
    kind = request.args.get("kind", "repair")
    query = request.args.get("q", "")[:80].strip()
    if lat is None or lng is None or not (-90 <= lat <= 90 and -180 <= lng <= 180) or not (0 < radius <= 50) or kind not in ("repair", "parts"):
        return jsonify(success=False, message="Valid location, radius (1–50 km) and category required."), 400
    provider = "Google Maps"
    notice = ""
    try:
        rows = nearby_places(lat, lng, radius, kind, query)
    except Exception:
        current_app.logger.info("Google Places unavailable; attempting OpenStreetMap.")
        try:
            # The fallback finds shops by category, not actual inventory or item availability.
            rows = nearby_osm_places(lat, lng, radius, kind)
            provider = "OpenStreetMap"
            notice = "Google Maps unavailable. Showing OpenStreetMap category matches; confirm items, services and prices directly."
        except Exception:
            return jsonify(success=False, message="Nearby listings temporarily unavailable. Open Google Maps to search directly."), 503
    if request.args.get("open_now") == "true":
        rows = [row for row in rows if row["open_now"] is True]
    if request.args.get("sort") == "rating":
        rows.sort(key=lambda row: row.get("rating_avg") or 0, reverse=True)
    return jsonify(success=True, data=rows, source=provider, notice=notice)



@social_bp.route("/api/geocode/reverse", methods=["GET"])
def api_reverse_geocode():
    lat = request.args.get("lat", type=float)
    lng = request.args.get("lng", type=float)
    if lat is None or lng is None:
        return jsonify({"success": False, "message": "Latitude and longitude are required"}), 400
    try:
        r = requests.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"lat": lat, "lon": lng, "format": "jsonv2", "addressdetails": 1},
            headers={"User-Agent": "AutoCareExpress/2.0 (support@autocare-express.in)"},
            timeout=6,
        )
        if r.status_code == 200:
            j = r.json()
            addr = j.get("address") or {}
            locality = addr.get("suburb") or addr.get("neighbourhood") or addr.get("road") or addr.get("village") or ""
            city = addr.get("city") or addr.get("town") or addr.get("state_district") or addr.get("county") or ""
            pincode = addr.get("postcode") or ""
            label = ", ".join(p for p in (locality, city, pincode) if p) or j.get("display_name", f"{lat:.4f}, {lng:.4f}")
            return jsonify({"success": True, "data": {"label": label, "locality": locality, "city": city, "pincode": pincode, "lat": lat, "lng": lng}})
    except Exception:
        pass
    return jsonify({
        "success": True,
        "data": {"label": f"Coordinates ({lat:.4f}, {lng:.4f})", "locality": "", "city": "", "pincode": "", "lat": lat, "lng": lng, "fallback": True},
    })


@social_bp.route("/api/garages", methods=["GET"])
@social_bp.route("/api/service-centers", methods=["GET"])
@social_bp.route("/api/mechanics", methods=["GET"])
def api_list_garages():
    q_txt = sanitize(request.args.get("q", "")).lower()
    spec = sanitize(request.args.get("specialization", "")).lower()
    towing = request.args.get("towing") == "true"
    available = request.args.get("available") == "true"
    verified_only = request.args.get("verified") == "true"
    min_rating = request.args.get("min_rating", type=float)
    max_dist = request.args.get("max_distance", type=float)
    sort_by = sanitize(request.args.get("sort", "distance")).lower()
    lat = request.args.get("lat", type=float)
    lng = request.args.get("lng", type=float)

    rows = Garage.query.filter_by(is_active=True).all()
    out = []
    for g in rows:
        d = g.to_dict()
        d["is_registered"] = True
        if q_txt and q_txt not in (g.name + " " + g.address + " " + (g.city or "") + " " + (g.pincode or "")).lower():
            continue
        if spec and spec not in d["specializations"].lower():
            continue
        if towing and not g.offers_towing:
            continue
        if available and not g.is_available:
            continue
        if verified_only and not g.is_verified:
            continue
        if min_rating is not None and float(g.rating_avg or 0) < min_rating:
            continue
        if lat is not None and lng is not None and (g.lat is None or g.lng is None) and max_dist is not None:
            continue
        if lat is not None and lng is not None and g.lat is not None and g.lng is not None:
            dist = haversine_km(lat, lng, g.lat, g.lng)
            if max_dist is not None and dist > max_dist:
                continue
            d["distance_km"] = dist
        out.append(d)
    if sort_by == "rating":
        out.sort(key=lambda x: float(x.get("rating_avg") or 0), reverse=True)
    elif lat is not None and lng is not None:
        out.sort(key=lambda x: x.get("distance_km") if x.get("distance_km") is not None else 9999)

    external = []
    if request.args.get("include_external") == "true" and lat is not None and lng is not None:
        radius_m = int(min(50000, max(2000, (max_dist or 10) * 1000)))
        brand_filter = sanitize(request.args.get("brand", "")).lower()
        try:
            ov_q = f'[out:json][timeout:6];(node["shop"="car_repair"](around:{radius_m},{lat},{lng});node["shop"="car"](around:{radius_m},{lat},{lng}););out 10;'
            ov_r = requests.post("https://overpass-api.de/api/interpreter", data={"data": ov_q}, timeout=6)
            if ov_r.status_code == 200:
                for el in (ov_r.json().get("elements") or [])[:10]:
                    tags = el.get("tags") or {}
                    name = tags.get("name")
                    if not name:
                        continue
                    if brand_filter and brand_filter not in name.lower() and brand_filter not in (tags.get("brand") or "").lower():
                        continue
                    dist = haversine_km(lat, lng, el["lat"], el["lon"])
                    is_showroom = tags.get("shop") == "car"
                    external.append({
                        "id": f"ext_{el['id']}",
                        "name": name,
                        "address": tags.get("addr:street") or tags.get("addr:full") or "External Map Listing",
                        "city": tags.get("addr:city") or "",
                        "lat": el["lat"],
                        "lng": el["lon"],
                        "distance_km": dist,
                        "phone": tags.get("phone") or tags.get("contact:phone") or "",
                        "website": tags.get("website") or "",
                        "is_registered": False,
                        "is_verified": False,
                        "category_label": "Dealership / Showroom" if is_showroom else "External Workshop",
                    })
        except Exception:
            pass

    return jsonify({"success": True, "data": out, "external": external})


@social_bp.route("/api/garages/<int:gid>/directions", methods=["GET"])
def api_garage_directions(gid):
    g = db.session.get(Garage, gid)
    if not g:
        return jsonify({"success": False, "message": "Garage not found"}), 404
    return jsonify({"success": True, "data": {"lat": g.lat, "lng": g.lng, "address": g.address}})


@social_bp.route("/api/garages/<int:gid>/favorite", methods=["POST"])
@login_required
def api_favorite_garage(gid):
    uid = session["user_id"]
    fav = FavoriteGarage.query.filter_by(user_id=uid, garage_id=gid).first()
    if fav:
        db.session.delete(fav)
        db.session.commit()
        return jsonify({"success": True, "favorited": False})
    db.session.add(FavoriteGarage(user_id=uid, garage_id=gid))
    db.session.commit()
    return jsonify({"success": True, "favorited": True})


@social_bp.route("/api/notifications", methods=["GET"])
@login_required
def api_notifications():
    rows = Notification.query.filter_by(user_id=session["user_id"]).order_by(Notification.created_at.desc()).limit(25).all()
    unread = Notification.query.filter_by(user_id=session["user_id"], is_read=False).count()
    return jsonify({"success": True, "unread_count": unread, "data": [{"id": n.id, "title": n.title, "message": n.message, "is_read": n.is_read, "link_url": n.link_url} for n in rows]})


@social_bp.route("/api/notifications/read", methods=["POST"])
@login_required
def api_read_all_notifications():
    Notification.query.filter_by(user_id=session["user_id"], is_read=False).update({"is_read": True})
    db.session.commit()
    return jsonify({"success": True})


@social_bp.route("/api/notifications/<int:nid>/read", methods=["POST"])
@login_required
def api_read_one_notification(nid):
    n = Notification.query.filter_by(id=nid, user_id=session["user_id"]).first()
    if n:
        n.is_read = True
        db.session.commit()
    return jsonify({"success": True})


@social_bp.route("/api/messages", methods=["GET", "POST"])
@login_required
def api_messages():
    uid = session["user_id"]
    if request.method == "GET":
        rows = Message.query.filter((Message.sender_id == uid) | (Message.receiver_id == uid)).order_by(Message.created_at.desc()).limit(40).all()
        return jsonify({"success": True, "data": [{"id": m.id, "sender_id": m.sender_id, "receiver_id": m.receiver_id, "body": m.body} for m in rows]})
    data = request.get_json() or {}
    m = Message(sender_id=uid, receiver_id=int(data["receiver_id"]), body=sanitize(data.get("body", "")))
    db.session.add(m)
    db.session.commit()
    return jsonify({"success": True, "data": {"id": m.id}}), 201


@social_bp.route("/api/support/tickets", methods=["GET", "POST"])
@login_required
def api_support_tickets():
    uid = session["user_id"]
    if request.method == "GET":
        rows = SupportTicket.query.filter_by(user_id=uid).order_by(SupportTicket.created_at.desc()).all()
        return jsonify({"success": True, "data": [{"id": t.id, "subject": t.subject, "description": t.description, "status": t.status} for t in rows]})
    data = request.get_json() or {}
    t = SupportTicket(user_id=uid, subject=sanitize(data.get("subject", "")), description=sanitize(data.get("description", "")))
    db.session.add(t)
    db.session.commit()
    return jsonify({"success": True, "data": {"id": t.id}}), 201


@social_bp.route("/api/warranties", methods=["GET"])
@login_required
def api_warranties():
    rows = WarrantyRecord.query.filter_by(user_id=session["user_id"]).all()
    return jsonify({"success": True, "data": [{"id": w.id, "item_name": w.item_name, "expiry_date": w.expiry_date} for w in rows]})


@social_bp.route("/api/reviews", methods=["GET", "POST"])
def api_reviews():
    if request.method == "GET":
        rows = Review.query.order_by(Review.created_at.desc()).limit(30).all()
        return jsonify({"success": True, "data": [{
            "id": r.id, "user_name": r.user.name if r.user else "Customer",
            "target_type": r.target_type, "target_id": r.target_id,
            "rating": r.rating, "title": r.title, "comment": r.comment,
        } for r in rows]})
    if not session.get("user_id"):
        return jsonify({"success": False, "message": "Login required"}), 401
    data = request.get_json() or {}
    r = Review(
        user_id=session["user_id"], target_type=sanitize(data.get("target_type", "garage")),
        target_id=int(data.get("target_id") or 1), rating=max(1, min(5, int(data.get("rating") or 5))),
        comment=sanitize(data.get("comment", "")),
    )
    db.session.add(r)
    db.session.commit()
    return jsonify({"success": True, "message": "Review published"}), 201


@social_bp.route("/api/search", methods=["GET"])
def api_global_search():
    q = sanitize(request.args.get("q", "")).lower()
    if len(q) < 2:
        return jsonify({"success": True, "data": {"services": [], "parts": [], "garages": []}})
    svcs = ServiceCatalog.query.filter(ServiceCatalog.name.ilike(f"%{q}%")).limit(4).all()
    parts = Product.query.filter((Product.name.ilike(f"%{q}%")) | (Product.oem_part_number.ilike(f"%{q}%"))).limit(4).all()
    garages = Garage.query.filter((Garage.name.ilike(f"%{q}%")) | (Garage.city.ilike(f"%{q}%"))).limit(4).all()
    return jsonify({
        "success": True,
        "data": {
            "services": [{"id": s.id, "name": s.name, "url": "/booking"} for s in svcs],
            "parts": [{"id": p.id, "name": p.name, "url": f"/parts?q={p.name}"} for p in parts],
            "garages": [{"id": g.id, "name": g.name, "url": "/nearby-mechanics"} for g in garages],
        },
    })
