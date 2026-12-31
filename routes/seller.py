import json
from decimal import Decimal
from datetime import datetime, timezone, timedelta
from flask import Blueprint, jsonify, request, session
from auth_utils import role_required, sanitize, slugify
from extensions import db
from services.operations import price
from models import ProductCategory, VehiclePartCompatibility, SHIPMENT_STAGES, User, Order, OrderItem, Payment, Product, ReturnRequest, Review, SellerProfile, Shipment, ShipmentEvent
from services.notification_service import notify_user

seller_bp = Blueprint("seller", __name__)


@seller_bp.route("/api/seller/dashboard", methods=["GET"])
@role_required("seller")
def api_seller_dashboard():
    uid = session["user_id"]
    sp = SellerProfile.query.filter_by(user_id=uid).first()
    products = Product.query.filter_by(seller_id=uid, is_active=True).all()
    order_ids = [oi.order_id for oi in OrderItem.query.filter_by(seller_id=uid).all()]
    orders = Order.query.filter(Order.id.in_(order_ids)).order_by(Order.created_at.desc()).all() if order_ids else []
    returns = ReturnRequest.query.filter_by(seller_id=uid).all()
    earnings = sum(float(o.total_amount) for o in orders if o.payment_status == "paid")

    stats={"total_products":len(products),"low_stock_count":sum(p.stock_quantity <= (p.low_stock_threshold or 5) for p in products),"pending_orders":sum(o.order_status in ("placed","confirmed") for o in orders),"total_earnings":round(earnings,2)}
    stats.update(low_stock_alerts=stats["low_stock_count"],pending_shipments=stats["pending_orders"])
    store={k:getattr(sp,k,"") for k in ("store_name","verification_status","gst_number","store_address","city","state","pincode","store_description","business_phone","business_email")}
    cash={p.entity_id:p.id for p in Payment.query.filter_by(merchant_user_id=uid,entity_type="order",gateway="offline",status="pending_offline").all()}
    records=[]
    for o in orders:
        sh=Shipment.query.filter_by(order_id=o.id,seller_id=uid).first()
        addr=json.loads(o.shipping_address_json or "{}")
        destination=", ".join(str(addr.get(k) or "") for k in ("line1","city","pincode")) if o.order_status!="cancelled" and (o.payment_status in ("paid","cod_pending")) else ""
        records.append({"destination":destination,"id":o.id,"pending_cash_id":cash.get(o.id),"order_number":o.order_number,"order_status":o.order_status,"payment_status":o.payment_status,"total_amount":float(o.total_amount),
          "items":[{"product_name":i.product_name,"quantity":i.quantity,"line_total":float(i.line_total)} for i in o.items if i.seller_id==uid],
          "shipment":{k:getattr(sh,k,None) for k in ("current_stage","source","courier_partner","tracking_number","last_location")} if sh else {}})
    reviews=Review.query.filter(Review.target_type=="product",Review.target_id.in_([p.id for p in products])).all() if products else []
    days=[(datetime.now(timezone.utc).date()-timedelta(days=i)).isoformat() for i in range(6,-1,-1)]
    return jsonify(success=True,data={"profile":store,"store":store,"seller":{"name":db.session.get(User,uid).name},"stats":stats,"counts":stats,"total_earnings":round(earnings,2),
       "products":[{"id":p.id,"name":p.name,"sku":p.sku,"brand":p.brand,"oem_part_number":p.oem_part_number,"category":p.category.name if p.category else "Spare Part","selling_price":float(p.selling_price),"mrp":float(p.mrp or p.selling_price),"gst_rate":float(p.gst_rate or 18),"stock_quantity":p.stock_quantity} for p in products],"orders":records,
       "returns":[{"id":r.id,"order_id":r.order_id,"request_type":r.request_type,"status":r.status,"reason":r.reason} for r in returns],
       "reviews":[{"id":r.id,"customer_name":r.user.name if r.user else "Customer","rating":r.rating,"comment":r.comment,"provider_reply":r.seller_reply} for r in reviews],
       "daily_sales":[{"date":day,"revenue":sum(float(o.total_amount) for o in orders if o.payment_status=="paid" and o.created_at.date().isoformat()==day)} for day in days]})


@seller_bp.route("/api/seller/profile", methods=["GET", "PUT"])
@role_required("seller")
def api_seller_profile():
    sp = SellerProfile.query.filter_by(user_id=session["user_id"]).first()
    if request.method == "GET":
        return jsonify({"success": True, "data": {"store_name": sp.store_name if sp else "", "gst_number": sp.gst_number if sp else ""}})
    data = request.get_json() or {}
    if sp:
        for fld in ("store_name", "store_description", "store_address", "city", "state", "pincode", "gst_number"):
            if fld in data:
                setattr(sp, fld, sanitize(data[fld]))
        db.session.commit()
    return jsonify({"success": True, "message": "Seller profile updated"})


@seller_bp.route("/api/seller/products", methods=["POST"])
@role_required("seller")
def api_seller_add_product():
    data = request.get_json() or {}
    name = sanitize(data.get("name", ""))
    if not name:
        return jsonify({"success": False, "message": "Product name is required"}), 400
    try:
        amount = price(data.get("selling_price"))
        mrp = price(data.get("mrp") or amount)
        category = db.session.get(ProductCategory,int(data["category_id"])) if data.get("category_id") else None
        stock = int(data.get("stock_quantity") or 0)
        if amount > mrp or stock < 0 or (data.get("category_id") and not category):
            raise ValueError()
    except (TypeError,ValueError):
        return jsonify(success=False,message="Check category, stock and price. Price must be positive and at most MRP."),400
    p = Product(
        seller_id=session["user_id"],
        category_id=int(data["category_id"]) if data.get("category_id") else None,
        name=name, slug=slugify(name), brand=sanitize(data.get("brand", "")),
        oem_part_number=sanitize(data.get("oem_part_number", "")),
        sku=sanitize(data.get("sku", "")) or None,
        description=sanitize(data.get("description", "")),
        selling_price=amount,
        mrp=mrp,
        gst_rate=category.default_gst_rate if category else 18,
        stock_quantity=max(0, int(data.get("stock_quantity") or 0)),
    )
    rules = data.get("compatibilities", [])
    if not isinstance(rules,list) or len(rules)>50:
        return jsonify(success=False,message="Check compatibility list"),400
    for row in rules:
        if not isinstance(row,dict) or not isinstance(row.get("brand"),str) or not isinstance(row.get("model") or "",str):
            return jsonify(success=False,message="Check vehicle details"),400
        brand, model = sanitize(row["brand"]), sanitize(row.get("model") or "")
        if not brand or max(len(brand),len(model))>80 or (brand.lower()=="universal" and model):
            return jsonify(success=False,message="Enter a vehicle make for this model"),400
        p.compatibilities.append(VehiclePartCompatibility(brand=brand, model=model or None, compatibility_status="seller_declared"))
    db.session.add(p)
    db.session.commit()
    return jsonify({"success": True, "message": "Product added", "data": {"id": p.id, "name": p.name}}), 201


@seller_bp.route("/api/seller/products/<int:pid>", methods=["PUT", "DELETE"])
@role_required("seller")
def api_seller_manage_product(pid):
    p = Product.query.filter_by(id=pid, seller_id=session["user_id"]).first()
    if not p:
        return jsonify({"success": False, "message": "Product not found"}), 404
    if request.method == "DELETE":
        p.is_active = False
        db.session.commit()
        return jsonify({"success": True, "message": "Product deleted"})
    data = request.get_json() or {}
    if "selling_price" in data:
        try:
            amount = price(data["selling_price"])
            if p.mrp and amount > p.mrp:
                raise ValueError()
            p.selling_price = amount
        except ValueError:
            return jsonify(success=False,message="Enter a positive price up to MRP"),400
    if "stock_quantity" in data:
        p.stock_quantity = max(0, int(data["stock_quantity"]))
    db.session.commit()
    return jsonify({"success": True, "message": "Product updated"})


@seller_bp.route("/api/seller/orders/<int:oid>/shipment", methods=["POST", "PUT"])
@role_required("seller")
def api_seller_update_shipment(oid):
    sh = Shipment.query.filter_by(order_id=oid, seller_id=session["user_id"]).first()
    if not sh:
        return jsonify({"success": False, "message": "Shipment not found"}), 404
    data = request.get_json() or {}
    stage = sanitize(data.get("stage", sh.current_stage))
    o = db.session.get(Order, oid)
    if stage not in SHIPMENT_STAGES or (o and o.order_status == "cancelled") or (sh.current_stage in SHIPMENT_STAGES and SHIPMENT_STAGES.index(stage)<SHIPMENT_STAGES.index(sh.current_stage)):
        return jsonify(success=False,message="Invalid shipment stage"),409
    if o and o.payment_status not in ("paid","cod_pending") and stage != "Order placed":
        return jsonify(success=False,message="Await payment confirmation"),409
    sh.current_stage = stage
    if data.get("courier_partner"):
        sh.courier_partner = sanitize(data["courier_partner"])
    if data.get("tracking_number"):
        sh.tracking_number = sanitize(data["tracking_number"])
    if data.get("location"):
        sh.last_location = sanitize(data["location"])
    db.session.add(ShipmentEvent(shipment_id=sh.id, stage=stage, location=sh.last_location, description=sanitize(data.get("description", "")), source="seller_managed"))
    o = db.session.get(Order, oid)
    if o and stage == "Delivered":
        o.order_status = "delivered"
    db.session.commit()
    if o:
        notify_user(o.user_id, f"Order {o.order_number} shipment update: {stage}", "order", "Shipment Update", "/orders")
    return jsonify({"success": True, "message": "Shipment updated"})


@seller_bp.route("/api/seller/returns/<int:rid>", methods=["PUT"])
@role_required("seller")
def api_seller_return(rid):
    rr = ReturnRequest.query.filter_by(id=rid, seller_id=session["user_id"]).first()
    if not rr:
        return jsonify({"success": False, "message": "Return request not found"}), 404
    rr.status = sanitize((request.get_json() or {}).get("status", "Return approved"))
    db.session.commit()
    return jsonify({"success": True, "message": "Return status updated"})


@seller_bp.route("/api/seller/reviews/<int:rid>/reply", methods=["POST"])
@role_required("seller")
def api_seller_reply_review(rid):
    r = db.session.get(Review, rid)
    if not r or r.target_type != "product" or not Product.query.filter_by(id=r.target_id,seller_id=session["user_id"]).first():
        return jsonify({"success": False, "message": "Review not found"}), 404
    r.seller_reply = sanitize((request.get_json() or {}).get("reply", ""))
    db.session.commit()
    return jsonify({"success": True, "message": "Reply posted"})


@seller_bp.route("/api/seller/payments/onboarding", methods=["GET", "POST"])
@role_required("seller")
def api_seller_payment_onboarding():
    sp = SellerProfile.query.filter_by(user_id=session["user_id"]).first()
    if not sp:
        return jsonify({"success": False, "message": "Seller profile not found"}), 404
    if request.method == "POST":
        data = request.get_json() or {}
        acct = sanitize(data.get("razorpay_account_id", ""))
        if acct:
            sp.razorpay_account_id = acct
            sp.kyc_status = "submitted_pending_provider"
            sp.settlement_status = "linked_pending_kyc"
            db.session.commit()
            return jsonify({"success": True, "message": "Linked account reference saved (pending Razorpay Route KYC)"})
    return jsonify({
        "success": True,
        "data": {
            "razorpay_account_id": sp.razorpay_account_id,
            "kyc_status": sp.kyc_status or "not_started",
            "settlement_status": sp.settlement_status or "unconnected",
        },
    })


@seller_bp.route("/api/seller/payments/settlements", methods=["GET"])
@role_required("seller")
def api_seller_settlements():
    rows = Payment.query.filter_by(merchant_user_id=session["user_id"]).order_by(Payment.created_at.desc()).all()
    return jsonify({
        "success": True,
        "data": [{
            "payment_ref": p.payment_ref,
            "amount": float(p.amount),
            "paid_amount": float(p.paid_amount or 0),
            "customer_payment_status": p.status,
            "transfer_status": p.transfer_status,
            "settlement_status": p.settlement_status,
            "transfer_id": p.transfer_id,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        } for p in rows],
    })
