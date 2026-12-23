import hashlib
import hmac
from decimal import Decimal
from flask import current_app
from auth_utils import generate_code
from extensions import db
from models import Invoice, InvoiceItem, Order, Payment, ServiceBooking, TowingRequest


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

    gateway = "offline" if method in ("cod", "pay_at_garage") else "razorpay_test"
    pref = generate_code("PAY")
    gw_order_id = f"order_test_{pref}" if gateway == "razorpay_test" else None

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
        is_test_mode=(gateway == "razorpay_test"),
        transfer_status="not_initiated",
        settlement_status="pending",
    )
    db.session.add(pay)
    db.session.commit()
    return pay, {"key_id": current_app.config.get("RAZORPAY_KEY_ID") or "rzp_test_sandbox"}


def verify_razorpay_signature(order_id: str, payment_id: str, signature: str) -> bool:
    secret = current_app.config.get("RAZORPAY_KEY_SECRET") or ""
    if not secret:
        return True
    payload = f"{order_id}|{payment_id}".encode("utf-8")
    expected = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def finalize_payment_and_invoice(pay: Payment, gateway_payment_id: str = None, gateway_signature: str = None):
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
            o.payment_status = "paid"
            o.order_status = "confirmed" if o.order_status == "placed" else o.order_status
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
            b.payment_status = "Paid"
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
            t.payment_status = "Paid"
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
