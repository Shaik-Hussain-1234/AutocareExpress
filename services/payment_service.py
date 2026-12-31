import hashlib
import hmac
from decimal import Decimal
from flask import current_app
from auth_utils import generate_code
from extensions import db
from models import Invoice, InvoiceItem, Order, Payment, SellerProfile, ServiceBooking, TowingRequest, User


from services import cashfree_service, rewards_service

def get_checkout_context(user_id: int, entity_type: str, entity_id: int) -> dict:
    u = db.session.get(User, user_id)
    key_id = current_app.config.get("RAZORPAY_KEY_ID") or ""
    key_secret = current_app.config.get("RAZORPAY_KEY_SECRET") or ""
    rzp_configured = bool(key_id and key_secret and key_id.startswith("rzp_test_" if current_app.config.get("PAYMENT_MODE")=="test" else "rzp_live_"))
    cf_configured=cashfree_service.configured()
    # Do not fulfil real purchases with a hosted sandbox transaction.
    if current_app.config.get("DIRECT_UPI_ENABLED") and current_app.config.get("PAYMENT_MODE")!="live":
        rzp_configured = cf_configured = False
    demo_available = bool(current_app.config.get("LOCAL_DEMO_MODE") or current_app.config.get("TESTING"))

    if entity_type == "order":
        o = Order.query.filter_by(id=entity_id, user_id=user_id).first()
        if not o:
            raise ValueError("Order not found or access denied")
        merchant_uid = o.items[0].seller_id if o.items else None
        sp = SellerProfile.query.filter_by(user_id=merchant_uid).first() if merchant_uid else None
        return {
            "entity_type": "order",
            "entity_id": o.id,
            "reference_code": o.order_number,
            "merchant_name": sp.store_name if sp else "AutoCare Verified Seller",
            "merchant_address": f"{sp.store_address}, {sp.city}" if sp else "",
            "subtotal": float(o.subtotal),
            "tax_amount": float(o.tax_amount),
            "shipping_fee": float(o.shipping_fee or 0),
            "discount_amount": float(o.discount_amount or 0),
            "total_amount": float(o.total_amount),
            "payment_status": o.payment_status,
            "offline_allowed": bool(current_app.config.get("ALLOW_OFFLINE_PAYMENTS")),
            "offline_label": "Cash on Delivery / Pay at Store",
            "cashfree_configured": cf_configured, "preferred_gateway": ("cashfree" if cf_configured and current_app.config.get("PAYMENT_GATEWAY")!="razorpay" else "razorpay"), "razorpay_configured": rzp_configured, "demo_available": demo_available, "payment_mode": current_app.config.get("PAYMENT_MODE","test"),
            "razorpay_key_id": key_id if rzp_configured else None,
            "customer": {"name": u.name, "email": u.email, "phone": u.phone or ""},
            "items": [{"name": oi.product_name, "quantity": oi.quantity, "unit_price": float(oi.unit_price), "gst_rate": float(oi.gst_rate), "line_total": float(oi.line_total)} for oi in o.items],
        }
    if entity_type == "booking":
        b = ServiceBooking.query.filter_by(id=entity_id, user_id=user_id).first()
        if not b:
            raise ValueError("Service booking not found or access denied")
        gross = Decimal(str(b.final_amount or b.estimated_amount or 0))
        reward,discount=rewards_service.checkout_rewards(b)
        amt=float(gross-discount)
        return {
            "entity_type": "booking",
            "entity_id": b.id,
            "reference_code": b.booking_code,
            "merchant_name": b.garage.name if b.garage else "AutoCare Workshop",
            "merchant_address": f"{b.garage.address}, {b.garage.city}" if b.garage else "",
            "subtotal": round(float(gross) / 1.18, 2),
            "tax_amount": round(float(gross) - (float(gross) / 1.18), 2),
            "shipping_fee": 0.0,
            "discount_amount": float(discount), "rewards": reward,
            "total_amount": amt,
            "payment_status": b.payment_status,
            "offline_allowed": bool(current_app.config.get("ALLOW_OFFLINE_PAYMENTS")),
            "offline_label": "Pay at Garage",
            "cashfree_configured": cf_configured, "preferred_gateway": ("cashfree" if cf_configured and current_app.config.get("PAYMENT_GATEWAY")!="razorpay" else "razorpay"), "razorpay_configured": rzp_configured, "demo_available": demo_available, "payment_mode": current_app.config.get("PAYMENT_MODE","test"),
            "razorpay_key_id": key_id if rzp_configured else None,
            "customer": {"name": u.name, "email": u.email, "phone": u.phone or ""},
            "items": [{"name": bi.service_name, "quantity": 1, "unit_price": float(bi.price), "gst_rate": float(bi.tax_rate or 18), "line_total": float(bi.price)} for bi in b.items],
        }
    if entity_type == "towing":
        t = TowingRequest.query.filter_by(id=entity_id, user_id=user_id).first()
        if not t:
            raise ValueError("Towing request not found or access denied")
        amt = float(t.final_charge or t.estimated_charge or 0)
        return {
            "entity_type": "towing",
            "entity_id": t.id,
            "reference_code": t.towing_code,
            "merchant_name": t.garage.name if t.garage else "Towing Provider",
            "merchant_address": t.pickup_address,
            "subtotal": round(amt / 1.18, 2),
            "tax_amount": round(amt - (amt / 1.18), 2),
            "shipping_fee": 0.0,
            "discount_amount": 0.0,
            "total_amount": amt,
            "payment_status": t.payment_status,
            "offline_allowed": bool(current_app.config.get("ALLOW_OFFLINE_PAYMENTS")),
            "offline_label": "Pay Towing Operator / Garage",
            "cashfree_configured": cf_configured, "preferred_gateway": ("cashfree" if cf_configured and current_app.config.get("PAYMENT_GATEWAY")!="razorpay" else "razorpay"), "razorpay_configured": rzp_configured, "demo_available": demo_available, "payment_mode": current_app.config.get("PAYMENT_MODE","test"),
            "razorpay_key_id": key_id if rzp_configured else None,
            "customer": {"name": u.name, "email": u.email, "phone": u.phone or ""},
            "items": [{"name": f"Emergency Towing ({t.emergency_type})", "quantity": 1, "unit_price": amt, "gst_rate": 18.0, "line_total": amt}],
        }
    raise ValueError("Unsupported payment target")


def create_payment_intent(user_id, entity_type, entity_id, method="razorpay", idempotency_key=None, partial_amount=None, redeem_points=0):
    ctx=get_checkout_context(user_id,entity_type,entity_id)
    model={"order":Order,"booking":ServiceBooking,"towing":TowingRequest}[entity_type]
    obj=model.query.filter_by(id=entity_id,user_id=user_id).with_for_update(of=model).first()
    if not obj: raise ValueError("Payment target not found")
    if str(obj.payment_status).lower()=="paid" or Payment.query.filter_by(entity_type=entity_type,entity_id=entity_id,status="paid").first(): raise ValueError("This reference is already paid.")
    state=getattr(obj,"status",getattr(obj,"order_status",""))
    if state in ("Cancelled","Rejected","Cancelled or unavailable","cancelled","refunded"):raise ValueError("Cancelled references cannot be paid.")
    if entity_type=="booking" and state in ("Booking submitted","Awaiting customer approval"):raise ValueError("Wait for workshop confirmation and approve any quotation before payment.")
    if method not in ("direct","razorpay","cashfree","online","upi","card","netbanking","cod","cash","pay_at_garage","pay_at_store","demo"):raise ValueError("Unsupported payment method.")
    ctx=get_checkout_context(user_id,entity_type,entity_id)
    amount=Decimal(str(ctx["total_amount"])).quantize(Decimal("0.01"))
    if redeem_points:
        if entity_type!="booking":raise ValueError("Loyalty discounts apply to vehicle services only.")
        applied=ctx.get("rewards",{}).get("applied_points",0)
        if applied and applied!=redeem_points:raise ValueError("Retry with the already applied reward.")
        if not applied:
            amount-=rewards_service.reserve(obj,redeem_points,amount)
    if not amount.is_finite() or amount<=0:raise ValueError("Payable amount must be greater than zero.")
    if partial_amount is not None and partial_amount!=amount:raise ValueError("Partial payment is not supported. Pay the full outstanding amount.")
    direct=method=="direct"
    if direct:
        from services.merchant_upi import profile_for
        profile=profile_for(entity_type,obj)
        if not profile:raise ValueError("Direct UPI is unavailable for this purchase.")
        db.session.refresh(profile,with_for_update=True)
    offline=method in ("cod","cash","pay_at_garage","pay_at_store")
    if offline and not ctx["offline_allowed"]:raise ValueError("Online payment only. Cash on delivery is disabled.")
    if offline and entity_type=="order" and len({i.seller_id for i in obj.items})!=1:raise ValueError("Cash on delivery is available for single-seller orders only.")
    selected=method if method in ("razorpay","cashfree") else ctx["preferred_gateway"]
    configured=ctx["cashfree_configured"] if selected=="cashfree" else ctx["razorpay_configured"]
    demo=method=="demo" or (current_app.config.get("TESTING") and not configured and not offline and not direct and method!="cashfree")
    if demo and not ctx["demo_available"]:raise ValueError("Simulated payment is disabled.")
    if not direct and not offline and not demo and not configured:raise ValueError("Online checkout is not configured. Set Cashfree or Razorpay credentials.")
    gateway="direct" if direct else "offline" if offline else "demo" if demo else selected+"_"+ctx["payment_mode"]
    extra={"key_id":ctx["razorpay_key_id"],"razorpay_configured":ctx["razorpay_configured"],"cashfree_configured":ctx["cashfree_configured"],"demo":demo}
    existing=Payment.query.filter_by(entity_type=entity_type,entity_id=entity_id,user_id=user_id).filter(Payment.status.in_(("created","pending_offline"))).first()
    if existing:
        if existing.gateway!=gateway:
            if existing.gateway=="direct" or (direct and existing.gateway=="offline"):
                raise ValueError("Resolve the pending payment before starting another.")
            if existing.gateway.startswith(("razorpay","cashfree")):raise ValueError("An online payment is already pending. Retry the original checkout.")
            existing.status="cancelled"
        elif existing.amount==amount:
            if gateway.startswith("cashfree"):
                o=cashfree_service.get_order(existing.gateway_order_id,ctx["payment_mode"])
                extra["payment_session_id"]=o.get("payment_session_id")
                extra["gateway_paid"]=o.get("order_status")=="PAID"
                if not extra["gateway_paid"] and not extra["payment_session_id"]:raise ValueError("Existing payment session unavailable. Contact support before retrying.")
            return existing,{**extra,"idempotent":True}
        else:raise ValueError("Amount has changed; contact the workshop before paying.")
    merchant_uid=obj.items[0].seller_id if entity_type=="order" and obj.items else obj.garage.owner_user_id if entity_type!="order" and obj.garage else None
    ref=generate_code("PAY");gateway_order=None
    if direct:
        gateway_order=profile.vpa
    if gateway.startswith("razorpay"):
        import razorpay
        try:
            client=razorpay.Client(auth=(ctx["razorpay_key_id"],current_app.config["RAZORPAY_KEY_SECRET"]))
            gateway_order=client.order.create({"amount":int(amount*100),"currency":"INR","receipt":ref,"notes":{"entity_type":entity_type,"entity_id":str(entity_id)}})["id"]
        except Exception:
            current_app.logger.exception("Razorpay order creation failed")
            raise ValueError("Unable to create Razorpay order. Check test keys or try again.")
    elif gateway.startswith("cashfree"):
        cashfree_order=cashfree_service.create_order(ref,amount,ctx["customer"],user_id,ctx["payment_mode"])
        gateway_order=cashfree_order["order_id"];extra["payment_session_id"]=cashfree_order["payment_session_id"]
    elif demo:gateway_order="demo_"+ref
    pay=Payment(payment_ref=ref,user_id=user_id,entity_type=entity_type,entity_id=entity_id,merchant_user_id=merchant_uid,gateway=gateway,gateway_order_id=gateway_order,amount=amount,status="created",is_test_mode=(demo or gateway.endswith("_test")))
    db.session.add(pay);db.session.commit()
    return pay,extra

def verify_razorpay_signature(order_id, payment_id, signature):
    secret=current_app.config.get("RAZORPAY_KEY_SECRET")
    if not secret or not order_id or not payment_id or not signature:return False
    return hmac.compare_digest(hmac.new(secret.encode(),f"{order_id}|{payment_id}".encode(),hashlib.sha256).hexdigest(),signature)

def validate_gateway_capture(pay, entity):
    try:
        return (entity.get("order_id")==pay.gateway_order_id and entity.get("status")=="captured"
            and str(entity.get("currency")).upper()=="INR" and int(entity.get("amount"))==int(pay.amount*100)
            and bool(entity.get("id")) and not Payment.query.filter(Payment.gateway_payment_id==entity["id"],Payment.id!=pay.id).first())
    except (ValueError,TypeError):return False

def confirm_offline(pay):
    pay.status="pending_offline";pay.paid_amount=Decimal("0.00")
    model={"order":Order,"booking":ServiceBooking,"towing":TowingRequest}[pay.entity_type]
    obj=db.session.get(model,pay.entity_id)
    obj.payment_status="cod_pending" if pay.entity_type=="order" else "Pay at Garage" if pay.entity_type=="booking" else "Pay Operator"
    db.session.commit()

def finalize_payment_and_invoice(pay: Payment, gateway_payment_id: str = None, gateway_signature: str = None):
    if pay.status=="paid":
        return pay,Invoice.query.filter_by(entity_type=pay.entity_type,entity_id=pay.entity_id,user_id=pay.user_id).first()
    pay.status="paid";pay.paid_amount=pay.amount
    pay.gateway_payment_id=gateway_payment_id or f"cash_{pay.payment_ref}";pay.gateway_signature=gateway_signature

    subtotal = Decimal("0.00")
    tax_amt = Decimal("0.00")
    discount_amt = Decimal("0.00")
    total_amt = pay.amount
    inv_items = []

    if pay.entity_type == "order":
        o = db.session.get(Order, pay.entity_id)
        if o:
            if pay.status == "paid":
                o.payment_status = "paid"
                o.order_status = "confirmed" if o.order_status == "placed" else o.order_status
            else:
                o.payment_status = "cod_pending"
            subtotal, tax_amt, discount_amt, total_amt = o.subtotal, o.tax_amount, o.discount_amount or Decimal("0.00"), o.total_amount
            for oi in o.items:
                inv_items.append(InvoiceItem(
                    description=oi.product_name, quantity=oi.quantity,
                    unit_price=oi.unit_price, gst_rate=oi.gst_rate,
                    tax_amount=oi.tax_amount, line_total=oi.line_total,
                ))
    elif pay.entity_type == "booking":
        b = db.session.get(ServiceBooking, pay.entity_id)
        if b:
            b.payment_status = "Paid" if pay.status == "paid" else "Pay at Garage"
            tx=rewards_service.redeemed(b.id)
            discount_amt=Decimal(tx.discount) if tx else Decimal("0.00")
            gross=total_amt+discount_amt
            subtotal=(gross/Decimal("1.18")).quantize(Decimal("0.01"));tax_amt=gross-subtotal
            inv_items.append(InvoiceItem(
                description=f"Vehicle Service ({b.booking_code})", quantity=1,
                unit_price=subtotal, gst_rate=Decimal("18.00"),
                tax_amount=tax_amt, line_total=gross,
            ))
    elif pay.entity_type == "towing":
        t = db.session.get(TowingRequest, pay.entity_id)
        if t:
            t.payment_status = "Paid" if pay.status == "paid" else "Pay Operator"
            subtotal = (total_amt / Decimal("1.18")).quantize(Decimal("0.01"))
            tax_amt = total_amt - subtotal
            inv_items.append(InvoiceItem(
                description=f"Emergency Towing ({t.towing_code})", quantity=1,
                unit_price=subtotal, gst_rate=Decimal("18.00"),
                tax_amount=tax_amt, line_total=total_amt,
            ))

    inv = Invoice.query.filter_by(entity_type=pay.entity_type, entity_id=pay.entity_id).first()
    if not inv:
        inv = Invoice(
            invoice_number=generate_code("INV"),
            verify_token=generate_code("QR"),
            user_id=pay.user_id,
            entity_type=pay.entity_type,
            entity_id=pay.entity_id,
            subtotal=subtotal,
            tax_amount=tax_amt,
            discount_amount=discount_amt,
            total_amount=total_amt,
            payment_ref=pay.payment_ref, merchant_user_id=pay.merchant_user_id,
            is_test_mode=pay.is_test_mode,
        )
        for ii in inv_items:
            inv.items.append(ii)
        db.session.add(inv)

    if pay.entity_type=="booking":rewards_service.award_paid_completed(b)
    db.session.commit()
    return pay, inv

def cancel_pending_attempt(user_id,entity_type,entity_id):
    """Only cancel attempts that cannot independently capture money."""
    model={"order":Order,"booking":ServiceBooking,"towing":TowingRequest}.get(entity_type)
    if model is None:raise ValueError("Invalid payment target.")
    target=model.query.filter_by(id=entity_id,user_id=user_id).with_for_update(of=model).first()
    if target is None:raise LookupError("Payment target not found.")
    if str(target.payment_status).lower()=="paid" or Payment.query.filter_by(user_id=user_id,entity_type=entity_type,entity_id=entity_id,status="paid").first():
        raise ValueError("Payment already completed. Contact support for refunds.")
    attempts=Payment.query.filter_by(user_id=user_id,entity_type=entity_type,entity_id=entity_id).filter(Payment.status.in_(("created","pending_offline"))).with_for_update().all()
    if any(p.gateway not in ("demo","offline") for p in attempts):
        raise ValueError("Online provider payment is unresolved. Verify its status or contact support before cancellation; it may still be captured.")
    for pay in attempts:pay.status="cancelled"
    db.session.flush()
    if entity_type=="booking":rewards_service.release_unpaid_reservation(entity_id,user_id)
    target.payment_status="pending" if entity_type=="order" else "Unpaid"
    return len(attempts)
