import json
from datetime import datetime, timedelta, timezone
from services.operations import included_tax
from decimal import Decimal
from flask import Blueprint, current_app, jsonify, request, session
from auth_utils import generate_code, log_audit, login_required, sanitize, validate_phone
from extensions import db
from models import (
    CartItem,
    Coupon,
    InventoryLog,
    Order,
    OrderItem,
    Product,
    ReturnRequest,
    SHIPMENT_STAGES,
    Shipment,
    ShipmentEvent,
    ShoppingCart,
    WarrantyRecord, Payment,
)
from services.notification_service import notify_user

orders_bp = Blueprint("orders", __name__)


def _serialize_order(o: Order) -> dict:
    return {
        "id": o.id, "order_number": o.order_number, "subtotal": float(o.subtotal),
        "tax_amount": float(o.tax_amount), "discount_amount": float(o.discount_amount or 0),
        "shipping_fee": float(o.shipping_fee or 0), "total_amount": float(o.total_amount),
        "coupon_code": o.coupon_code, "payment_method": o.payment_method,
        "payment_status": o.payment_status, "order_status": o.order_status,
        "shipping_address": json.loads(o.shipping_address_json or "{}"),
        "billing_address": json.loads(o.billing_address_json or "{}"),
        "items": [{
            "id": oi.id, "product_id": oi.product_id, "seller_id": oi.seller_id,
            "product_name": oi.product_name, "quantity": oi.quantity,
            "unit_price": float(oi.unit_price), "gst_rate": float(oi.gst_rate),
            "tax_amount": float(oi.tax_amount), "line_total": float(oi.line_total),
        } for oi in o.items],
        "shipments": [{
            "id": s.id, "seller_id": s.seller_id, "courier_partner": s.courier_partner,
            "tracking_number": s.tracking_number, "current_stage": s.current_stage,
            "stages": SHIPMENT_STAGES, "source": s.source, "last_location": s.last_location,
            "estimated_delivery_date": s.estimated_delivery_date,
            "events": [{"stage": e.stage, "location": e.location, "description": e.description, "event_time": e.event_time.isoformat()} for e in s.events],
        } for s in o.shipments],
        "created_at": o.created_at.isoformat(),
    }


@orders_bp.route("/api/orders", methods=["POST"])
@login_required
def api_create_order():
    uid = session["user_id"]
    cart = ShoppingCart.query.filter_by(user_id=uid).first()
    if not cart or not cart.items:
        return jsonify({"success": False, "message": "Shopping cart is empty"}), 400

    data = request.get_json() or {}
    coupon_code = sanitize(data.get("coupon_code", "")).upper() or None
    pay_method = sanitize(data.get("payment_method", "razorpay")).lower()

    address=data.get("shipping_address") or {}
    if not isinstance(address,dict) or any(not str(address.get(k,"")).strip() for k in ("name","phone","line1","city","pincode")) or not validate_phone(str(address["phone"])) or not str(address["pincode"]).isdigit() or len(str(address["pincode"]))!=6:
        return jsonify(success=False,message="Complete delivery address, mobile and six-digit pincode required"),400
    if pay_method=="cod" and not current_app.config.get("ALLOW_OFFLINE_PAYMENTS"):
        return jsonify(success=False,message="Online payment only. Cash on delivery is disabled."),400
    if pay_method not in ("online","cashfree","razorpay","card","upi","netbanking","cod"):
        return jsonify(success=False,message="Unsupported payment method"),400
    sub = Decimal("0.00")
    tax = Decimal("0.00")
    order_items = []
    sellers = set()

    for ci in cart.items:
        p = db.session.get(Product, ci.product_id)
        if not p or not p.is_active or p.stock_quantity < ci.quantity:
            return jsonify({"success": False, "message": f"Insufficient stock for {p.name if p else 'item'}"}), 400
        up = Decimal(str(p.selling_price))
        gst = Decimal(str(p.gst_rate if p.gst_rate is not None else 18))
        lsub = up * ci.quantity
        ltax = included_tax(lsub, gst)
        sub += lsub
        tax += ltax
        sellers.add(p.seller_id)
        if not Product.query.filter(Product.id==p.id,Product.stock_quantity>=ci.quantity).update({Product.stock_quantity:Product.stock_quantity-ci.quantity},synchronize_session=False):
            db.session.rollback();return jsonify(success=False,message="Insufficient stock"),409
        db.session.add(InventoryLog(product_id=p.id, change_qty=-ci.quantity, reason="Order placed"))
        warr_exp = (datetime.now(timezone.utc).date() + timedelta(days=30 * p.warranty_months)).isoformat() if p.warranty_months else None
        order_items.append(OrderItem(
            product_id=p.id, seller_id=p.seller_id, product_name=p.name, quantity=ci.quantity,
            unit_price=up, gst_rate=gst, tax_amount=ltax, line_total=lsub,
            warranty_months=p.warranty_months, warranty_expiry=warr_exp,
        ))

    if pay_method=="cod" and len(sellers)!=1:
        db.session.rollback();return jsonify(success=False,message="For cash on delivery, order parts from one seller at a time."),400
    discount = Decimal("0.00")
    if coupon_code:
        cp = Coupon.query.filter_by(code=coupon_code, is_active=True).first()
        if cp and sub >= (cp.min_order_amount or 0):
            discount = (sub * cp.discount_value / Decimal("100")).quantize(Decimal("0.01")) if cp.discount_type == "percent" else min(sub, cp.discount_value)
            if cp.max_discount and discount > cp.max_discount:
                discount = cp.max_discount

    shipping = Decimal("0.00") if sub >= Decimal("1000.00") else Decimal("79.00")
    total = max(Decimal("0.00"), sub + shipping - discount)

    o = Order(
        order_number=generate_code("ORD"), user_id=uid, subtotal=sub-tax, tax_amount=tax,
        discount_amount=discount, shipping_fee=shipping, total_amount=total,
        coupon_code=coupon_code, payment_method=pay_method,
        payment_status="cod_pending" if pay_method == "cod" else "pending",
        order_status="placed",
        shipping_address_json=json.dumps(data.get("shipping_address") or {}),
        billing_address_json=json.dumps(data.get("billing_address") or {}),
    )
    db.session.add(o)
    db.session.flush()
    for oi in order_items:
        o.items.append(oi)
        if oi.warranty_months:
            db.session.add(WarrantyRecord(user_id=uid, item_name=oi.product_name, source_type="order", source_id=o.id, warranty_months=oi.warranty_months, expiry_date=oi.warranty_expiry))

    for sid in sellers:
        sh = Shipment(order_id=o.id, seller_id=sid, current_stage="Order placed", source="seller_managed")
        db.session.add(sh)
        db.session.flush()
        db.session.add(ShipmentEvent(shipment_id=sh.id, stage="Order placed", description="Order received by seller", source="seller_managed"))


    if pay_method=="cod":
        db.session.add(Payment(payment_ref=generate_code("PAY"),user_id=uid,entity_type="order",entity_id=o.id,merchant_user_id=next(iter(sellers)),gateway="offline",amount=total,status="pending_offline",is_test_mode=False))
    CartItem.query.filter_by(cart_id=cart.id).delete()
    db.session.commit()
    for sid in sellers: notify_user(sid,f"New spare parts order {o.order_number} received.","order","New Order","/seller/dashboard")
    notify_user(uid, f"Order {o.order_number} placed (₹{total:,.2f}).", "order", "Order Placed", "/orders")
    return jsonify({"success": True, "message": f"Order {o.order_number} placed", "data": _serialize_order(o)}), 201


@orders_bp.route("/api/orders/my", methods=["GET"])
@login_required
def api_my_orders():
    rows = Order.query.filter_by(user_id=session["user_id"]).order_by(Order.created_at.desc()).all()
    return jsonify({"success": True, "data": [_serialize_order(o) for o in rows]})


@orders_bp.route("/api/orders/<int:oid>/tracking", methods=["GET"])
@login_required
def api_order_tracking(oid):
    o = Order.query.filter_by(id=oid, user_id=session["user_id"]).first()
    if not o:
        return jsonify({"success": False, "message": "Order not found"}), 404
    return jsonify({"success": True, "data": _serialize_order(o)})


@orders_bp.route("/api/orders/<int:oid>/reorder", methods=["POST"])
@login_required
def api_reorder(oid):
    o = Order.query.filter_by(id=oid, user_id=session["user_id"]).first()
    if not o:
        return jsonify({"success": False, "message": "Order not found"}), 404
    cart = ShoppingCart.query.filter_by(user_id=session["user_id"]).first()
    if not cart:
        cart = ShoppingCart(user_id=session["user_id"])
        db.session.add(cart)
        db.session.flush()
    for oi in o.items:
        if oi.product_id:
            db.session.add(CartItem(cart_id=cart.id, product_id=oi.product_id, quantity=oi.quantity))
    db.session.commit()
    return jsonify({"success": True, "message": "Items added to cart"})


@orders_bp.route("/api/orders/<int:oid>/cancel", methods=["POST"])
@login_required
def api_cancel_order(oid):
    o = Order.query.filter_by(id=oid, user_id=session["user_id"]).first()
    if not o:
        return jsonify({"success": False, "message": "Order not found"}), 404
    if o.order_status=="cancelled": return jsonify(success=True,message="Order already cancelled")
    if o.order_status not in ("placed","confirmed") or o.payment_status=="paid" or any(sh.current_stage not in ("Order placed","Payment confirmed","Seller confirmed","Order processing") for sh in o.shipments):
        return jsonify(success=False,message="Order cannot be cancelled here; contact the seller for assistance"),409
    from services.payment_service import cancel_pending_attempt
    try:cancel_pending_attempt(session["user_id"],"order",o.id)
    except ValueError as exc:
        db.session.rollback();return jsonify(success=False,message=str(exc)),409
    for item in o.items:
        if item.product_id:
            Product.query.filter_by(id=item.product_id).update({Product.stock_quantity:Product.stock_quantity+item.quantity},synchronize_session=False)
            db.session.add(InventoryLog(product_id=item.product_id,change_qty=item.quantity,reason="Order cancelled"))
    Payment.query.filter_by(entity_type="order",entity_id=o.id,status="pending_offline").update({"status":"cancelled"})
    o.order_status = "cancelled"
    o.payment_status = "cancelled"
    db.session.commit()
    return jsonify({"success": True, "message": "Order cancelled"})


@orders_bp.route("/api/orders/<int:oid>/returns", methods=["POST"])
@login_required
def api_request_return(oid):
    o = Order.query.filter_by(id=oid, user_id=session["user_id"]).first()
    if not o:
        return jsonify({"success": False, "message": "Order not found"}), 404
    data = request.get_json() or {}
    if o.order_status != "delivered": return jsonify(success=False,message="Only delivered orders can be returned"),409
    if ReturnRequest.query.filter_by(order_id=o.id,user_id=session["user_id"]).first(): return jsonify(success=False,message="Return already requested"),409
    rr = ReturnRequest(
        order_id=o.id, user_id=session["user_id"],
        seller_id=o.items[0].seller_id if o.items else None,
        request_type=sanitize(data.get("request_type", "return")),
        reason=sanitize(data.get("reason", "Product return")),
        refund_amount=o.total_amount,
    )
    db.session.add(rr)
    db.session.commit()
    return jsonify({"success": True, "message": "Return request submitted"}), 201


@orders_bp.route("/api/returns/my", methods=["GET"])
@login_required
def api_my_returns():
    rows = ReturnRequest.query.filter_by(user_id=session["user_id"]).all()
    return jsonify({"success": True, "data": [{"id": r.id, "order_id": r.order_id, "status": r.status, "reason": r.reason} for r in rows]})


@orders_bp.route("/api/webhooks/shiprocket", methods=["POST"])
def api_shiprocket_webhook():
    # Explicitly unavailable until a verified courier integration is installed.
    return jsonify(success=False,message="Courier integration not configured; use seller-managed tracking"),501
