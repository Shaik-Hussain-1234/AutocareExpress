from decimal import Decimal
from flask import Blueprint, current_app, jsonify, request, send_file, session
from auth_utils import log_audit, login_required, sanitize
from extensions import db
from models import Invoice, InvoiceItem, Order, Payment, SellerProfile, ServiceBooking, TowingRequest, User
from services.notification_service import notify_user
from services.payment_service import create_payment_intent, finalize_payment_and_invoice, get_checkout_context, verify_razorpay_signature
from services.pdf_service import build_invoice_pdf

payments_bp = Blueprint("payments", __name__)


@payments_bp.route("/api/payments/context", methods=["GET"])
@login_required
def api_payment_context():
    entity_type = sanitize(request.args.get("entity_type", "")).lower()
    entity_id = request.args.get("entity_id", type=int) or 0
    if entity_type not in ("order", "booking", "towing") or not entity_id:
        return jsonify({"success": False, "message": "Invalid payment target"}), 400
    try:
        ctx = get_checkout_context(session["user_id"], entity_type, entity_id)
        return jsonify({"success": True, "data": ctx})
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 404


@payments_bp.route("/api/payments/create-intent", methods=["POST"])
@login_required
def api_create_payment_intent():
    data = request.get_json() or {}
    entity_type = sanitize(data.get("entity_type", "")).lower()
    entity_id = int(data.get("entity_id") or 0)
    method = sanitize(data.get("method", "razorpay")).lower()
    idem_key = sanitize(data.get("idempotency_key", "")) or None
    partial_amt = Decimal(str(data["partial_amount"])) if data.get("partial_amount") else None
    if entity_type not in ("order", "booking", "towing") or not entity_id:
        return jsonify({"success": False, "message": "Invalid payment target"}), 400
    try:
        pay, meta = create_payment_intent(session["user_id"], entity_type, entity_id, method, idem_key, partial_amt)
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400
    return jsonify({
        "success": True,
        "data": {
            "payment_id": pay.id, "payment_ref": pay.payment_ref, "gateway": pay.gateway,
            "gateway_order_id": pay.gateway_order_id, "amount": float(pay.amount),
            "amount_paise": int(pay.amount * 100), "currency": pay.currency,
            "is_test_mode": pay.is_test_mode, **meta,
        },
    })


@payments_bp.route("/api/payments/verify", methods=["POST"])
@login_required
def api_verify_payment():
    data = request.get_json() or {}
    pay_id = int(data.get("payment_id") or 0)
    pay = Payment.query.filter_by(id=pay_id, user_id=session["user_id"]).first()
    if not pay:
        return jsonify({"success": False, "message": "Payment record not found"}), 404
    if pay.status == "paid":
        inv = Invoice.query.filter_by(entity_type=pay.entity_type, entity_id=pay.entity_id).first()
        return jsonify({"success": True, "message": "Payment already verified", "data": {"payment_ref": pay.payment_ref, "invoice_id": inv.id if inv else None}})

    gw_order = sanitize(data.get("razorpay_order_id", pay.gateway_order_id or ""))
    gw_pay = sanitize(data.get("razorpay_payment_id", ""))
    gw_sig = sanitize(data.get("razorpay_signature", ""))

    if pay.gateway == "razorpay_test":
        if current_app.config.get("RAZORPAY_KEY_SECRET"):
            if not verify_razorpay_signature(gw_order, gw_pay, gw_sig):
                pay.status = "failed"
                db.session.commit()
                return jsonify({"success": False, "message": "Signature verification failed"}), 400
        else:
            gw_pay = gw_pay or f"pay_test_{pay.payment_ref}"

    pay, inv = finalize_payment_and_invoice(pay, gateway_payment_id=gw_pay, gateway_signature=gw_sig)
    notify_user(pay.user_id, f"Test payment of ₹{pay.paid_amount:,.2f} confirmed. Invoice {inv.invoice_number} ready.", "payment", "Payment Confirmed", f"/api/invoices/{inv.id}/pdf")
    return jsonify({"success": True, "message": "Payment confirmed & invoice generated", "data": {"payment_ref": pay.payment_ref, "invoice_id": inv.id}})


@payments_bp.route("/api/webhooks/razorpay", methods=["POST"])
def api_razorpay_webhook():
    return jsonify({"success": True})


@payments_bp.route("/api/payments/history", methods=["GET"])
@login_required
def api_payment_history():
    rows = Payment.query.filter_by(user_id=session["user_id"]).order_by(Payment.created_at.desc()).all()
    return jsonify({"success": True, "data": [{"id": p.id, "payment_ref": p.payment_ref, "amount": float(p.amount), "status": p.status} for p in rows]})


@payments_bp.route("/api/invoices/<int:iid>/pdf", methods=["GET"])
@login_required
def api_download_invoice(iid):
    inv = Invoice.query.filter_by(id=iid, user_id=session["user_id"]).first()
    if not inv:
        return jsonify({"success": False, "message": "Invoice not found"}), 404
    cust = db.session.get(User, inv.user_id)
    buf = build_invoice_pdf(inv, cust, inv.items)
    return send_file(buf, mimetype="application/pdf", download_name=f"{inv.invoice_number}.pdf", as_attachment=True)


@payments_bp.route("/api/orders/<int:oid>/invoice", methods=["GET"])
@login_required
def api_order_invoice(oid):
    o = Order.query.filter_by(id=oid, user_id=session["user_id"]).first()
    if not o:
        return jsonify({"success": False, "message": "Order not found"}), 404
    cust = db.session.get(User, o.user_id)
    inv = Invoice.query.filter_by(entity_type="order", entity_id=oid, user_id=session["user_id"]).first()
    if not inv:
        inv = Invoice(
            invoice_number=f"PRO-{o.order_number}", verify_token="UNPAID-PROFORMA",
            user_id=o.user_id, entity_type="order", entity_id=o.id,
            subtotal=o.subtotal, tax_amount=o.tax_amount, discount_amount=o.discount_amount or 0,
            total_amount=o.total_amount, payment_ref=o.payment_method.upper(), is_test_mode=False,
        )
        items = [InvoiceItem(description=oi.product_name, quantity=oi.quantity, unit_price=oi.unit_price, gst_rate=oi.gst_rate, tax_amount=oi.tax_amount, line_total=oi.line_total) for oi in o.items]
        status_label = "UNPAID / COD PRO FORMA"
    else:
        items = inv.items
        status_label = "PAID" if o.payment_status == "paid" else "UNPAID"
    sp = SellerProfile.query.filter_by(user_id=o.items[0].seller_id).first() if o.items else None
    buf = build_invoice_pdf(inv, cust, items, status_label=status_label, merchant_name=sp.store_name if sp else "AutoCare Seller")
    return send_file(buf, mimetype="application/pdf", download_name=f"AutoCare_Invoice_{o.order_number}.pdf", as_attachment=True)


@payments_bp.route("/api/bookings/<int:bid>/invoice", methods=["GET"])
@login_required
def api_booking_invoice(bid):
    b = ServiceBooking.query.filter_by(id=bid, user_id=session["user_id"]).first()
    if not b:
        return jsonify({"success": False, "message": "Booking not found"}), 404
    cust = db.session.get(User, b.user_id)
    inv = Invoice.query.filter_by(entity_type="booking", entity_id=bid, user_id=session["user_id"]).first()
    if not inv:
        tot = Decimal(str(b.final_amount or b.estimated_amount or 0))
        sub = (tot / Decimal("1.18")).quantize(Decimal("0.01"))
        inv = Invoice(
            invoice_number=f"PRO-{b.booking_code}", verify_token="UNPAID-PROFORMA",
            user_id=b.user_id, entity_type="booking", entity_id=b.id,
            subtotal=sub, tax_amount=tot - sub, discount_amount=Decimal("0.00"),
            total_amount=tot, payment_ref="PENDING", is_test_mode=False,
        )
        items = [InvoiceItem(description=bi.service_name, quantity=1, unit_price=bi.price, gst_rate=bi.tax_rate or 18, tax_amount=Decimal("0.00"), line_total=bi.price) for bi in b.items]
        status_label = "UNPAID ESTIMATE"
    else:
        items = inv.items
        status_label = "PAID" if b.payment_status == "Paid" else "UNPAID"
    buf = build_invoice_pdf(inv, cust, items, status_label=status_label, merchant_name=b.garage.name if b.garage else "AutoCare Workshop", vehicle_info=f"| Vehicle: {b.vehicle_number}")
    return send_file(buf, mimetype="application/pdf", download_name=f"AutoCare_Invoice_{b.booking_code}.pdf", as_attachment=True)


@payments_bp.route("/api/invoices/verify/<token>", methods=["GET"])
def api_verify_invoice_token(token):
    inv = Invoice.query.filter_by(verify_token=token).first()
    if not inv:
        return jsonify({"success": False, "valid": False}), 404
    return jsonify({"success": True, "valid": True, "invoice_number": inv.invoice_number, "total_amount": float(inv.total_amount)})
