import hashlib
import hmac
from decimal import Decimal
from flask import current_app
from auth_utils import generate_code
from extensions import db
from models import Invoice, InvoiceItem, Order, Payment, SellerProfile, ServiceBooking, TowingRequest, User


def get_checkout_context(user_id: int, entity_type: str, entity_id: int) -> dict:
    u = db.session.get(User, user_id)
    key_id = current_app.config.get("RAZORPAY_KEY_ID") or ""
    key_secret = current_app.config.get("RAZORPAY_KEY_SECRET") or ""
    rzp_configured = bool(key_id and key_secret)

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
            "offline_allowed": True,
            "offline_label": "Cash on Delivery / Pay at Store",
            "razorpay_configured": rzp_configured,
            "razorpay_key_id": key_id if rzp_configured else None,
            "customer": {"name": u.name, "email": u.email, "phone": u.phone or ""},
            "items": [{"name": oi.product_name, "quantity": oi.quantity, "unit_price": float(oi.unit_price), "gst_rate": float(oi.gst_rate), "line_total": float(oi.line_total)} for oi in o.items],
        }
    if entity_type == "booking":
        b = ServiceBooking.query.filter_by(id=entity_id, user_id=user_id).first()
        if not b:
            raise ValueError("Service booking not found or access denied")
        amt = float(b.final_amount or b.estimated_amount or 0)
        return {
            "entity_type": "booking",
            "entity_id": b.id,
            "reference_code": b.booking_code,
            "merchant_name": b.garage.name if b.garage else "AutoCare Workshop",
            "merchant_address": f"{b.garage.address}, {b.garage.city}" if b.garage else "",
            "subtotal": round(amt / 1.18, 2),
            "tax_amount": round(amt - (amt / 1.18), 2),
            "shipping_fee": 0.0,
            "discount_amount": 0.0,
            "total_amount": amt,
            "payment_status": b.payment_status,
            "offline_allowed": True,
            "offline_label": "Pay at Garage",
            "razorpay_configured": rzp_configured,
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
            "offline_allowed": True,
            "offline_label": "Pay Towing Operator / Garage",
            "razorpay_configured": rzp_configured,
            "razorpay_key_id": key_id if rzp_configured else None,
            "customer": {"name": u.name, "email": u.email, "phone": u.phone or ""},
            "items": [{"name": f"Emergency Towing ({t.emergency_type})", "quantity": 1, "unit_price": amt, "gst_rate": 18.0, "line_total": amt}],
        }
    raise ValueError("Unsupported payment target")


def create_payment_intent(user_id: int, entity_type: str, entity_id: int, method: str = "razorpay", idempotency_key: str = None, partial_amount: Decimal = None):
    if idempotency_key:
        existing = Payment.query.filter_by(idempotency_key=idempotency_key, user_id=user_id).first()
        if existing:
            return existing, {"idempotent": True}

    amount = Decimal("0.00")
    merchant_uid = None
    if entity_type == "order":
        obj = Order.query.filter_by(id=entity_id, user_id=user_id).first()
        if not obj:
            raise ValueError("Order not found")
        amount = Decimal(str(obj.total_amount))
        if obj.items:
            merchant_uid = obj.items[0].seller_id
    elif entity_type == "booking":
        obj = ServiceBooking.query.filter_by(id=entity_id, user_id=user_id).first()
        if not obj:
            raise ValueError("Booking not found")
        amount = Decimal(str(obj.final_amount or obj.estimated_amount or 0))
        if obj.garage:
            merchant_uid = obj.garage.owner_user_id
    elif entity_type == "towing":
        obj = TowingRequest.query.filter_by(id=entity_id, user_id=user_id).first()
        if not obj:
            raise ValueError("Towing request not found")
        amount = Decimal(str(obj.final_charge or obj.estimated_charge or 0))
        if obj.garage:
            merchant_uid = obj.garage.owner_user_id
    else:
        raise ValueError("Unsupported payment target")

    if partial_amount and Decimal("0.00") < partial_amount < amount:
        amount = partial_amount
    if amount <= 0:
        raise ValueError("Payable amount must be greater than zero")

    is_offline = method in ("cod", "pay_at_garage", "pay_at_store")
    gateway = "offline" if is_offline else "razorpay_test"
    pref = generate_code("PAY")

    key_id = current_app.config.get("RAZORPAY_KEY_ID") or ""
    key_secret = current_app.config.get("RAZORPAY_KEY_SECRET") or ""
    gw_order_id = None

    if not is_offline and key_id and key_secret:
        try:
            import razorpay
            client = razorpay.Client(auth=(key_id, key_secret))
            rzp_order = client.order.create({
                "amount": int(amount * 100),
                "currency": "INR",
                "receipt": pref,
                "notes": {"entity_type": entity_type, "entity_id": str(entity_id)},
            })
            gw_order_id = rzp_order.get("id")
        except Exception as exc:
            raise ValueError(f"Razorpay order creation failed: {exc}")
    elif not is_offline:
        gw_order_id = f"order_test_{pref}"

    pay = Payment(
        payment_ref=pref,
        user_id=user_id,
        entity_type=entity_type,
        entity_id=entity_id,
        merchant_user_id=merchant_uid,
        gateway=gateway,
        gateway_order_id=gw_order_id,
        idempotency_key=idempotency_key,
        amount=amount,
        status="created",
        is_test_mode=(not is_offline),
        transfer_status="not_initiated",
        settlement_status="pending",
    )
    db.session.add(pay)
    db.session.commit()
    return pay, {"key_id": key_id or None, "razorpay_configured": bool(key_id and key_secret)}


def verify_razorpay_signature(order_id: str, payment_id: str, signature: str) -> bool:
    secret = current_app.config.get("RAZORPAY_KEY_SECRET") or ""
    if not secret:
        return True
    payload = f"{order_id}|{payment_id}".encode("utf-8")
    expected = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def finalize_payment_and_invoice(pay: Payment, gateway_payment_id: str = None, gateway_signature: str = None):
    if pay.gateway == "offline":
        pay.status = "pending_offline"
        pay.paid_amount = Decimal("0.00")
    else:
        pay.status = "paid"
        pay.paid_amount = pay.amount
        pay.gateway_payment_id = gateway_payment_id or f"pay_{pay.payment_ref}"
        pay.gateway_signature = gateway_signature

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
            subtotal = (total_amt / Decimal("1.18")).quantize(Decimal("0.01"))
            tax_amt = total_amt - subtotal
            inv_items.append(InvoiceItem(
                description=f"Vehicle Service ({b.booking_code})", quantity=1,
                unit_price=subtotal, gst_rate=Decimal("18.00"),
                tax_amount=tax_amt, line_total=total_amt,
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
            payment_ref=pay.payment_ref,
            is_test_mode=pay.is_test_mode,
        )
        for ii in inv_items:
            inv.items.append(ii)
        db.session.add(inv)

    db.session.commit()
    return pay, inv
