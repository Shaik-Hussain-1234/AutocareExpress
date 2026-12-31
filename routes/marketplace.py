from services.operations import included_tax
from decimal import Decimal
import math
from flask import Blueprint, jsonify, request, session
from auth_utils import login_required, sanitize
from extensions import db
from models import (
    CartItem,
    Coupon,
    Product,
    ProductCategory,
    RecentlyViewedProduct,
    SellerProfile,
    ShoppingCart,
    User,
    Vehicle,
    Wishlist,
)
from services.compatibility_engine import check_product_compatibility
from services.geo_service import haversine_km

marketplace_bp = Blueprint("marketplace", __name__)


def _serialize_product(p: Product, vehicle: Vehicle = None) -> dict:
    sp = SellerProfile.query.filter_by(user_id=p.seller_id).first()
    d = {
        "id": p.id, "seller_id": p.seller_id,
        "shop_name": sp.store_name if sp else (p.seller.name if p.seller else "AutoCare Seller"),
        "name": p.name, "brand": p.brand, "oem_part_number": p.oem_part_number,
        "sku": p.sku, "description": p.description, "selling_price": float(p.selling_price),
        "price": float(p.selling_price), "mrp": float(p.mrp or p.selling_price),
        "gst_rate": float(p.gst_rate if p.gst_rate is not None else 18), "stock_qty": p.stock_quantity,
        "category_name": p.category.name if p.category else "Spare Part",
        "rating_avg": (float(p.rating_avg or 0) if p.review_count else 0), "is_oem_verified": p.is_oem_verified, "is_demo": p.is_demo,
        "warranty_months": p.warranty_months, "delivery_days_est": p.delivery_days_est,
    }
    if vehicle:
        d["compatibility_status"] = check_product_compatibility(p, vehicle)
    return d


@marketplace_bp.route("/api/shops", methods=["GET"])
def api_list_shops():
    q_txt = sanitize(request.args.get("q", "")).lower()
    lat = request.args.get("lat", type=float)
    lng = request.args.get("lng", type=float)
    delivery = request.args.get("delivery") == "true"
    pickup = request.args.get("pickup") == "true"
    verified = request.args.get("verified") == "true"
    sort_by = sanitize(request.args.get("sort", "nearest")).lower()

    sellers = SellerProfile.query.all()
    out = []
    for sp in sellers:
        prods = Product.query.filter_by(seller_id=sp.user_id, is_active=True).all()
        if delivery and not sp.delivery_available:
            continue
        if pickup and not sp.pickup_available:
            continue
        if verified and sp.verification_status != "verified":
            continue
        brands = sorted({p.brand for p in prods if p.brand})[:8]
        cats = sorted({p.category.name for p in prods if p.category})[:6]
        if q_txt:
            hay = f"{sp.store_name} {sp.store_address or ''} {sp.city or ''} {sp.pincode or ''} {' '.join(brands)} {' '.join(p.name for p in prods)}".lower()
            if q_txt not in hay:
                continue
        dist = None
        if lat is not None and lng is not None and sp.lat is not None and sp.lng is not None:
            dist = haversine_km(lat, lng, sp.lat, sp.lng)
        out.append({
            "seller_id": sp.user_id,
            "store_name": sp.store_name,
            "store_description": sp.store_description,
            "store_address": sp.store_address,
            "city": sp.city,
            "state": sp.state,
            "pincode": sp.pincode,
            "lat": sp.lat,
            "lng": sp.lng,
            "distance_km": dist,
            "opening_time": sp.opening_time or "09:00 AM",
            "closing_time": sp.closing_time or "08:30 PM",
            "delivery_available": bool(sp.delivery_available),
            "pickup_available": bool(sp.pickup_available),
            "verification_status": sp.verification_status,
            "is_demo": bool(sp.is_demo),
            "product_count": len(prods),
            "brands": brands,
            "categories": cats,
            "rating_avg": round(sum((float(p.rating_avg or 0) if p.review_count else 0) for p in prods) / len(prods), 1) if prods else 0.0,
        })
    if sort_by == "rating":
        out.sort(key=lambda x: x["rating_avg"], reverse=True)
    elif lat is not None and lng is not None:
        out.sort(key=lambda x: x["distance_km"] if x["distance_km"] is not None else 9999)
    return jsonify({"success": True, "data": out})


@marketplace_bp.route("/api/shops/<int:seller_id>", methods=["GET"])
def api_shop_detail(seller_id):
    sp = SellerProfile.query.filter_by(user_id=seller_id).first()
    if not sp:
        return jsonify({"success": False, "message": "Shop not found"}), 404
    vid = request.args.get("vehicle_id", type=int)
    vehicle = Vehicle.query.filter_by(id=vid, user_id=session.get("user_id")).first() if vid and session.get("user_id") else None
    prods = Product.query.filter_by(seller_id=seller_id, is_active=True).all()
    return jsonify({
        "success": True,
        "data": {
            "shop": {
                "seller_id": sp.user_id, "store_name": sp.store_name, "store_description": sp.store_description,
                "store_address": sp.store_address, "city": sp.city, "state": sp.state, "pincode": sp.pincode,
                "opening_time": sp.opening_time or "09:00 AM", "closing_time": sp.closing_time or "08:30 PM",
                "delivery_available": bool(sp.delivery_available), "pickup_available": bool(sp.pickup_available),
                "verification_status": sp.verification_status, "is_demo": bool(sp.is_demo),
                "business_phone": sp.business_phone,
            },
            "products": [_serialize_product(p, vehicle) for p in prods],
        },
    })


@marketplace_bp.route("/api/parts/categories", methods=["GET"])
def api_part_categories():
    cats = ProductCategory.query.order_by(ProductCategory.name).all()
    return jsonify({"success": True, "data": [{"id": c.id, "name": c.name, "slug": c.slug, "gst_rate": float(c.default_gst_rate)} for c in cats]})


@marketplace_bp.route("/api/parts", methods=["GET"])
def api_list_parts():
    search = sanitize(request.args.get("search", "")).lower()
    cat_slug = sanitize(request.args.get("category", "")).lower()
    sort = sanitize(request.args.get("sort", "featured"))
    in_stock = request.args.get("in_stock") == "true"
    vid = request.args.get("vehicle_id", type=int)
    page = max(1, request.args.get("page", 1, type=int))
    per_page = min(50, max(1, request.args.get("per_page", 12, type=int)))

    q = Product.query.filter_by(is_active=True)
    if search:
        q = q.filter((Product.name.ilike(f"%{search}%")) | (Product.brand.ilike(f"%{search}%")) | (Product.oem_part_number.ilike(f"%{search}%")))
    if cat_slug:
        cat = ProductCategory.query.filter((ProductCategory.slug == cat_slug) | (ProductCategory.name.ilike(cat_slug))).first()
        if cat:
            q = q.filter(Product.category_id == cat.id)
    if in_stock:
        q = q.filter(Product.stock_quantity > 0)
    if sort == "price_asc":
        q = q.order_by(Product.selling_price.asc())
    elif sort == "price_desc":
        q = q.order_by(Product.selling_price.desc())
    elif sort == "rating":
        q = q.order_by(Product.rating_avg.desc())

    vehicle = Vehicle.query.filter_by(id=vid, user_id=session.get("user_id")).first() if vid and session.get("user_id") else None
    items = q.offset((page - 1) * per_page).limit(per_page).all()
    return jsonify({"success": True, "data": [_serialize_product(p, vehicle) for p in items], "total": q.count()})


@marketplace_bp.route("/api/parts/nearby-offers", methods=["GET"])
def api_nearby_part_offers():
    search = sanitize(request.args.get("q", "")).strip()
    lat, lng = request.args.get("lat", type=float), request.args.get("lng", type=float)
    radius = request.args.get("radius", 10, type=float)
    if not 2 <= len(search) <= 120 or lat is None or lng is None or not all(map(math.isfinite, (lat, lng, radius))) or not -90 <= lat <= 90 or not -180 <= lng <= 180 or not 0 < radius <= 100:
        return jsonify(success=False, message="Enter a part name or OEM number and select a valid location."), 400
    offers = []
    rows = (db.session.query(Product, SellerProfile)
            .join(SellerProfile, Product.seller_id == SellerProfile.user_id)
            .filter(Product.is_active.is_(True), Product.stock_quantity > 0,
                    SellerProfile.lat.isnot(None), SellerProfile.lng.isnot(None),
                    (Product.name.ilike(f"%{search}%")) | (Product.oem_part_number.ilike(f"%{search}%")) | (Product.brand.ilike(f"%{search}%")))
            .all())
    for product, shop in rows:
        distance = haversine_km(lat, lng, shop.lat, shop.lng)
        if distance > radius:
            continue
        offers.append({"id": product.id, "name": product.name, "brand": product.brand,
                       "oem_part_number": product.oem_part_number, "shop_name": shop.store_name,
                       "distance_km": round(distance, 2), "selling_price": float(product.selling_price),
                       "stock_qty": product.stock_quantity, "is_demo": bool(product.is_demo or shop.is_demo)})
    sort = request.args.get("sort", "price")
    offers.sort(key=lambda row: (row["distance_km"], row["selling_price"]) if sort == "distance" else (row["selling_price"], row["distance_km"]))
    return jsonify(success=True, data=offers[:50])


@marketplace_bp.route("/api/parts/<int:pid>", methods=["GET"])
def api_part_detail(pid):
    p = Product.query.filter_by(id=pid, is_active=True).first()
    if not p:
        return jsonify({"success": False, "message": "Product not found"}), 404
    return jsonify({"success": True, "data": _serialize_product(p)})


@marketplace_bp.route("/api/parts/compare", methods=["POST"])
def api_compare_parts():
    ids = (request.get_json() or {}).get("product_ids") or []
    rows = Product.query.filter(Product.id.in_(ids[:4]), Product.is_active == True).all()
    return jsonify({"success": True, "data": [_serialize_product(p) for p in rows]})


@marketplace_bp.route("/api/parts/recently-viewed", methods=["GET"])
@login_required
def api_recently_viewed():
    rows = RecentlyViewedProduct.query.filter_by(user_id=session["user_id"]).order_by(RecentlyViewedProduct.viewed_at.desc()).limit(8).all()
    return jsonify({"success": True, "data": [r.product_id for r in rows]})


@marketplace_bp.route("/api/wishlist", methods=["GET", "POST"])
@login_required
def api_wishlist():
    uid = session["user_id"]
    if request.method == "GET":
        rows = Wishlist.query.filter_by(user_id=uid).all()
        pids = [r.product_id for r in rows]
        prods = Product.query.filter(Product.id.in_(pids)).all() if pids else []
        return jsonify({"success": True, "data": [_serialize_product(p) for p in prods]})
    pid = int((request.get_json() or {}).get("product_id") or 0)
    existing = Wishlist.query.filter_by(user_id=uid, product_id=pid).first()
    if existing:
        db.session.delete(existing)
        db.session.commit()
        return jsonify({"success": True, "message": "Removed from wishlist"})
    db.session.add(Wishlist(user_id=uid, product_id=pid))
    db.session.commit()
    return jsonify({"success": True, "message": "Added to wishlist"})


def _get_or_create_cart(uid: int) -> ShoppingCart:
    cart = ShoppingCart.query.filter_by(user_id=uid).first()
    if not cart:
        cart = ShoppingCart(user_id=uid)
        db.session.add(cart)
        db.session.commit()
    return cart


def _cart_summary(cart: ShoppingCart, coupon_code: str = None) -> dict:
    items_out = []
    sub = Decimal("0.00")
    tax = Decimal("0.00")
    for ci in cart.items:
        p = ci.product
        if not p or not p.is_active:
            continue
        up = Decimal(str(p.selling_price))
        gst = Decimal(str(p.gst_rate if p.gst_rate is not None else 18))
        line_sub = up * ci.quantity
        line_tax = included_tax(line_sub, gst)
        sub += line_sub
        tax += line_tax
        items_out.append({
            "product_id": p.id, "product_name": p.name, "quantity": ci.quantity,
            "unit_price": float(up), "gst_rate": float(gst), "line_total": float(line_sub),
        })
    discount = Decimal("0.00")
    if coupon_code:
        cp = Coupon.query.filter_by(code=coupon_code.upper(), is_active=True).first()
        if cp and sub >= (cp.min_order_amount or 0):
            if cp.discount_type == "percent":
                discount = (sub * cp.discount_value / Decimal("100")).quantize(Decimal("0.01"))
                if cp.max_discount and discount > cp.max_discount:
                    discount = cp.max_discount
            else:
                discount = min(sub, cp.discount_value)
    shipping = Decimal("0.00") if sub >= Decimal("1000.00") or sub == 0 else Decimal("79.00")
    total = max(Decimal("0.00"), sub + shipping - discount)
    shop_name = None
    shop_address = None
    if cart.items and cart.items[0].product:
        sp = SellerProfile.query.filter_by(user_id=cart.items[0].product.seller_id).first()
        if sp:
            shop_name = sp.store_name
            shop_address = f"{sp.store_address}, {sp.city}"
    return {
        "items": items_out, "count": sum(i["quantity"] for i in items_out),
        "shop_name": shop_name, "shop_address": shop_address,
        "subtotal": float(sub), "tax_amount": float(tax), "shipping_fee": float(shipping),
        "discount_amount": float(discount), "total_amount": float(total),
    }


@marketplace_bp.route("/api/cart", methods=["GET", "POST", "PUT"])
@login_required
def api_cart():
    uid = session["user_id"]
    cart = _get_or_create_cart(uid)
    if request.method == "GET":
        return jsonify({"success": True, "data": _cart_summary(cart, request.args.get("coupon"))})

    data = request.get_json() or {}
    pid = int(data.get("product_id") or 0)
    qty = int(data.get("quantity") or 1)
    p = Product.query.filter_by(id=pid, is_active=True).first()
    if not p:
        return jsonify({"success": False, "message": "Product not found"}), 404
    if qty <= 0:
        return jsonify({"success": False, "message": "Quantity must be positive"}), 400

    ci = CartItem.query.filter_by(cart_id=cart.id, product_id=pid).first()
    # Single-shop cart enforcement
    existing_sellers = {item.product.seller_id for item in cart.items if item.product}
    if existing_sellers and p.seller_id not in existing_sellers:
        if not bool(data.get("switch_shop")):
            cur_sp = SellerProfile.query.filter_by(user_id=next(iter(existing_sellers))).first()
            new_sp = SellerProfile.query.filter_by(user_id=p.seller_id).first()
            return jsonify({
                "success": False,
                "conflict": True,
                "current_shop": cur_sp.store_name if cur_sp else "Another Shop",
                "new_shop": new_sp.store_name if new_sp else "New Shop",
                "message": "Your cart contains products from another shop. Would you like to clear your current cart and continue shopping from this store?",
            }), 409
        CartItem.query.filter_by(cart_id=cart.id).delete()
        db.session.flush()
        ci = None

    target_qty = qty if request.method == "PUT" else ((ci.quantity if ci else 0) + qty)
    if target_qty > p.stock_quantity:
        return jsonify({"success": False, "message": f"Only {p.stock_quantity} units available in stock"}), 400

    if ci:
        ci.quantity = target_qty
    else:
        db.session.add(CartItem(cart_id=cart.id, product_id=pid, quantity=target_qty))
    db.session.commit()
    return jsonify({"success": True, "message": "Cart updated", "data": _cart_summary(cart)})


@marketplace_bp.route("/api/cart/<int:pid>", methods=["DELETE"])
@login_required
def api_remove_cart_item(pid):
    cart = _get_or_create_cart(session["user_id"])
    CartItem.query.filter_by(cart_id=cart.id, product_id=pid).delete()
    db.session.commit()
    return jsonify({"success": True, "message": "Item removed"})
