from decimal import Decimal
from flask import Blueprint, current_app, jsonify, request, send_file, session
from auth_utils import log_audit, login_required, sanitize
from extensions import db
from models import Invoice, Payment, User
from services.notification_service import notify_user
from services.payment_service import create_payment_intent, finalize_payment_and_invoice, verify_razorpay_signature
from services.pdf_service import build_invoice_pdf

payments_bp = Blueprint("payments", __name__)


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
    inv = Invoice.query.filter_by(entity_type="order", entity_id=oid, user_id=session["user_id"]).first()
    if not inv:
        return jsonify({"success": False, "message": "Invoice not generated yet"}), 404
    cust = db.session.get(User, inv.user_id)
    buf = build_invoice_pdf(inv, cust, inv.items)
    return send_file(buf, mimetype="application/pdf", download_name=f"{inv.invoice_number}.pdf", as_attachment=True)


@payments_bp.route("/api/bookings/<int:bid>/invoice", methods=["GET"])
@login_required
def api_booking_invoice(bid):
    inv = Invoice.query.filter_by(entity_type="booking", entity_id=bid, user_id=session["user_id"]).first()
    if not inv:
        return jsonify({"success": False, "message": "Invoice not generated yet"}), 404
    cust = db.session.get(User, inv.user_id)
    buf = build_invoice_pdf(inv, cust, inv.items)
    return send_file(buf, mimetype="application/pdf", download_name=f"{inv.invoice_number}.pdf", as_attachment=True)


@payments_bp.route("/api/invoices/verify/<token>", methods=["GET"])
def api_verify_invoice_token(token):
    inv = Invoice.query.filter_by(verify_token=token).first()
    if not inv:
        return jsonify({"success": False, "valid": False}), 404
    return jsonify({"success": True, "valid": True, "invoice_number": inv.invoice_number, "total_amount": float(inv.total_amount)})
