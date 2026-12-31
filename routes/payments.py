from auth_utils import role_required, verify_password
from extensions import limiter
from models import DirectUPIConsent, MerchantUPI
from services.location_discovery import valid_coords
from services.merchant_upi import TARGETS, business, profile_for, qr, recipient
from sqlalchemy.exc import IntegrityError
import re


from decimal import Decimal, InvalidOperation
import hashlib, hmac
from flask import Blueprint, current_app, jsonify, request, send_file, session
from auth_utils import log_audit, login_required, sanitize
from extensions import db, csrf
from models import Invoice, InvoiceItem, Order, Payment, SellerProfile, ServiceBooking, TowingRequest, User
from services.notification_service import notify_user
from services.payment_service import create_payment_intent, finalize_payment_and_invoice, get_checkout_context, verify_razorpay_signature, validate_gateway_capture, confirm_offline, cancel_pending_attempt
from services.pdf_service import build_invoice_pdf
from services import cashfree_service, rewards_service

payments_bp = Blueprint("payments", __name__)


@payments_bp.route("/api/rewards",methods=["GET"])
@login_required
def api_rewards():
    return jsonify(success=True,data=rewards_service.wallet(session["user_id"]))


@payments_bp.route("/api/payments/context", methods=["GET"])
@login_required
def api_payment_context():
    entity_type = sanitize(request.args.get("entity_type", "")).lower()
    entity_id = request.args.get("entity_id", type=int) or 0
    if entity_type not in ("order", "booking", "towing") or not entity_id:
        return jsonify({"success": False, "message": "Invalid payment target"}), 400
    try:
        ctx = get_checkout_context(session["user_id"], entity_type, entity_id)
        active=Payment.query.filter_by(user_id=session["user_id"],entity_type=entity_type,entity_id=entity_id).filter(Payment.status.in_(("created","pending_offline"))).order_by(Payment.id.desc()).first()
        target=db.session.get(TARGETS[entity_type],entity_id)
        ctx["direct_available"]=bool(profile_for(entity_type,target)) and (not active or active.gateway=="direct")
        if entity_type=="order" and not recipient(entity_type,target):ctx["offline_allowed"]=False
        ctx["active_attempt"]={"id":active.id,"gateway":active.gateway,"amount":float(active.amount),"can_cancel":active.gateway in ("demo","offline")} if active else None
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
    try: partial_amt = Decimal(str(data["partial_amount"])) if data.get("partial_amount") is not None else None
    except InvalidOperation: return jsonify(success=False,message="Invalid amount"),400
    if entity_type not in ("order", "booking", "towing") or not entity_id:
        return jsonify({"success": False, "message": "Invalid payment target"}), 400
    try:
        pay, meta = create_payment_intent(session["user_id"], entity_type, entity_id, method, idem_key, partial_amt, int(data.get("redeem_points") or 0))
    except (ValueError,TypeError) as exc:
        db.session.rollback()
        return jsonify({"success": False, "message": str(exc)}), 400
    if pay.gateway=="direct":
        profile=db.session.get(MerchantUPI,pay.merchant_user_id)
        if not profile or profile.vpa!=pay.gateway_order_id:
            return jsonify(success=False,message="Contact the business to reconcile this request"),409
        meta["direct"]=qr(profile,pay)
    return jsonify({
        "success": True,
        "data": {
            "payment_id": pay.id, "payment_ref": pay.payment_ref, "gateway": pay.gateway,
            "gateway_order_id": pay.gateway_order_id, "amount": float(pay.amount),
            "amount_paise": int(pay.amount * 100), "currency": pay.currency,
            "is_test_mode": pay.is_test_mode, **meta,
        },
    })


@payments_bp.route("/api/payments/cancel-attempt",methods=["POST"])
@login_required
def api_cancel_attempt():
    data=request.get_json() or {}
    try:
        count=cancel_pending_attempt(session["user_id"],str(data.get("entity_type","")),int(data.get("entity_id") or 0))
        db.session.commit()
    except LookupError as exc:
        db.session.rollback();return jsonify(success=False,message=str(exc)),404
    except (ValueError,TypeError) as exc:
        db.session.rollback();return jsonify(success=False,message=str(exc)),409
    return jsonify(success=True,message="Payment attempt cancelled. No money collected. Your order or booking remains unpaid.",cancelled=count)


@payments_bp.route("/api/payments/verify", methods=["POST"])
@login_required
def api_verify_payment():
    data = request.get_json() or {}
    pay_id = int(data.get("payment_id") or 0)
    pay = Payment.query.filter_by(id=pay_id, user_id=session["user_id"]).with_for_update().first()
    if not pay:
        return jsonify({"success": False, "message": "Payment record not found"}), 404
    if pay.status == "paid":
        inv = Invoice.query.filter_by(entity_type=pay.entity_type, entity_id=pay.entity_id).first()
        return jsonify({"success": True, "message": "Payment already verified", "data": {"payment_ref": pay.payment_ref, "invoice_id": inv.id if inv else None}})

    if pay.status not in ("created","pending_offline"):
        return jsonify(success=False,message="Payment attempt is no longer valid"),409
    if pay.gateway=="direct":
        return jsonify(success=False,message="Only the merchant can confirm a bank credit"),409
    if pay.gateway=="offline":
        confirm_offline(pay)
        return jsonify(success=True,message="Cash payment arranged. Pay on delivery or at the workshop. No payment has been collected.",data={"payment_ref":pay.payment_ref,"invoice_id":None,"status":"pending_offline"})
    if pay.gateway=="demo":
        if not (current_app.config.get("TESTING") or current_app.config.get("LOCAL_DEMO_MODE")):
            return jsonify(success=False,message="Demo payments disabled"),403
        pay,inv=finalize_payment_and_invoice(pay,"demo_"+pay.payment_ref)
        notice="Simulated payment completed — no money was transferred."
    elif pay.gateway.startswith("cashfree"):
        try:payment_id=cashfree_service.verify_paid(pay)
        except ValueError:return jsonify(success=False,message="Payment status could not be confirmed. Retry verification."),503
        if not payment_id:return jsonify(success=False,message="Cashfree has not confirmed the full payment yet."),409
        pay,inv=finalize_payment_and_invoice(pay,payment_id)
        notice="Cashfree payment confirmed and invoice generated."
    else:
        order_id=sanitize(data.get("razorpay_order_id",""));payment_id=sanitize(data.get("razorpay_payment_id",""));signature=sanitize(data.get("razorpay_signature",""))
        if order_id!=pay.gateway_order_id or not verify_razorpay_signature(pay.gateway_order_id,payment_id,signature):return jsonify(success=False,message="Payment signature did not match"),400
        try:
            import razorpay
            client=razorpay.Client(auth=(current_app.config["RAZORPAY_KEY_ID"],current_app.config["RAZORPAY_KEY_SECRET"]))
            entity=client.payment.fetch(payment_id)
        except Exception:return jsonify(success=False,message="Payment status could not be confirmed. Retry verification."),503
        if not validate_gateway_capture(pay,entity):return jsonify(success=False,message="Payment has not been captured for the full correct amount. Check payment status before retrying."),409
        pay,inv=finalize_payment_and_invoice(pay,payment_id,signature)
        notice="Payment captured and invoice generated."
    notify_user(pay.user_id,notice,"payment","Payment update",f"/api/invoices/{inv.id}/pdf")
    return jsonify(success=True,message=notice,data={"payment_ref":pay.payment_ref,"invoice_id":inv.id,"status":"paid"})

@payments_bp.route("/api/webhooks/razorpay", methods=["POST"])
@csrf.exempt
def api_razorpay_webhook():
    secret=current_app.config.get("RAZORPAY_WEBHOOK_SECRET");signature=request.headers.get("X-Razorpay-Signature","");raw=request.get_data()
    if not secret or not signature or not hmac.compare_digest(hmac.new(secret.encode(),raw,hashlib.sha256).hexdigest(),signature):return jsonify(success=False,message="Invalid webhook signature"),401
    event=request.get_json(silent=True) or {}
    if event.get("event") not in ("payment.captured","order.paid"):return jsonify(success=True)
    entity=event.get("payload",{}).get("payment",{}).get("entity",{})
    pay=Payment.query.filter_by(gateway_order_id=entity.get("order_id")).with_for_update().first()
    if not pay or not pay.gateway.startswith("razorpay"):return jsonify(success=False,message="Payment reference not found"),404
    if pay.status=="paid":return jsonify(success=True)
    if pay.status!="created" or not validate_gateway_capture(pay,entity):return jsonify(success=False,message="Payment mismatch"),409
    pay,inv=finalize_payment_and_invoice(pay,entity["id"])
    notify_user(pay.user_id,"Payment captured and invoice generated.","payment","Payment confirmed",f"/api/invoices/{inv.id}/pdf")
    return jsonify(success=True)

@payments_bp.route("/api/webhooks/cashfree",methods=["POST"])
@csrf.exempt
def api_cashfree_webhook():
    raw=request.get_data()
    if not cashfree_service.valid_webhook(raw,request.headers.get("x-webhook-timestamp",""),request.headers.get("x-webhook-signature","")):
        return jsonify(success=False,message="Invalid Cashfree signature"),401
    event=request.get_json(silent=True) or {}
    if event.get("type")!="PAYMENT_SUCCESS_WEBHOOK":return jsonify(success=True)
    order_id=event.get("data",{}).get("order",{}).get("order_id")
    if not order_id:return jsonify(success=False,message="Order required"),400
    pay=Payment.query.filter_by(gateway_order_id=order_id).filter(Payment.gateway.in_(("cashfree_test","cashfree_live"))).with_for_update().first()
    if not pay:return jsonify(success=False,message="Payment reference not found"),404
    if pay.status=="paid":return jsonify(success=True)
    if pay.status!="created":return jsonify(success=False,message="Payment mismatch"),409
    try:payment_id=cashfree_service.verify_paid(pay)
    except ValueError:return jsonify(success=False,message="Provider verification unavailable"),503
    if not payment_id:return jsonify(success=False,message="Full captured amount not verified"),409
    pay,inv=finalize_payment_and_invoice(pay,payment_id)
    notify_user(pay.user_id,"Cashfree payment confirmed.","payment","Payment confirmed",f"/api/invoices/{inv.id}/pdf")
    return jsonify(success=True)

@payments_bp.route("/api/payments/<int:pid>/confirm-cash",methods=["POST"])
@login_required
def api_confirm_cash(pid):
    pay=Payment.query.filter_by(id=pid,merchant_user_id=session["user_id"],gateway="offline").with_for_update().first()
    if not pay:return jsonify(success=False,message="Payment not found"),404
    if pay.status=="paid":return jsonify(success=True,message="Cash already recorded")
    if pay.status!="pending_offline":return jsonify(success=False,message="Cash payment is not pending"),409
    model={"order":Order,"booking":ServiceBooking,"towing":TowingRequest}[pay.entity_type];target=db.session.get(model,pay.entity_id)
    if not target or getattr(target,"status",getattr(target,"order_status","")) in ("Cancelled","Rejected","cancelled","Cancelled or unavailable"):return jsonify(success=False,message="Reference is no longer payable"),409
    if (pay.entity_type=="order" and target.order_status!="delivered") or (pay.entity_type=="booking" and target.status not in ("Final billing","Ready for pickup or delivery","Vehicle delivered","Service completed")) or (pay.entity_type=="towing" and target.status not in ("Vehicle delivered to garage","Towing completed")):return jsonify(success=False,message="Confirm cash receipt only after the service or delivery is fulfilled"),409
    pay,inv=finalize_payment_and_invoice(pay)
    notify_user(pay.user_id,"Cash receipt recorded by your provider.","payment","Cash payment confirmed",f"/api/invoices/{inv.id}/pdf")
    return jsonify(success=True,message="Cash receipt recorded",data={"invoice_id":inv.id})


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
    pay=Payment.query.filter_by(payment_ref=inv.payment_ref,user_id=inv.user_id).first()
    buf = build_invoice_pdf(inv, cust, inv.items,status_label="DEMO / TEST PAYMENT" if inv.is_test_mode else "PAID" if pay and pay.status=="paid" else "UNPAID")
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
        status_label = "DEMO / TEST PAYMENT" if inv.is_test_mode else "PAID" if o.payment_status == "paid" else "UNPAID"
    sp = SellerProfile.query.filter_by(user_id=o.items[0].seller_id).first() if o.items else None
    buf = build_invoice_pdf(inv, cust, items, status_label=status_label, merchant_name=sp.store_name if sp else "AutoCare Seller")
    return send_file(buf, mimetype="application/pdf", download_name=f"AutoCare_Invoice_{o.order_number}.pdf", as_attachment=True)


@payments_bp.route("/api/bookings/<int:bid>/invoice", methods=["GET"])
@login_required
def api_booking_invoice(bid):
    b = db.session.get(ServiceBooking,bid)
    if not b or (b.user_id!=session["user_id"] and (not b.garage or b.garage.owner_user_id!=session["user_id"])):
        return jsonify({"success": False, "message": "Booking not found"}), 404
    cust = db.session.get(User, b.user_id)
    inv = Invoice.query.filter_by(entity_type="booking", entity_id=bid, user_id=b.user_id).first()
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
        status_label = "DEMO / TEST PAYMENT" if inv.is_test_mode else "PAID" if b.payment_status == "Paid" else "UNPAID"
    buf = build_invoice_pdf(inv, cust, items, status_label=status_label, merchant_name=b.garage.name if b.garage else "AutoCare Workshop", vehicle_info=f"| Vehicle: {b.vehicle_number}")
    return send_file(buf, mimetype="application/pdf", download_name=f"AutoCare_Invoice_{b.booking_code}.pdf", as_attachment=True)


@payments_bp.route("/api/invoices/verify/<token>", methods=["GET"])
def api_verify_invoice_token(token):
    inv = Invoice.query.filter_by(verify_token=token).first()
    if not inv:
        return jsonify({"success": False, "valid": False}), 404
    return jsonify({"success": True, "valid": True, "invoice_number": inv.invoice_number, "total_amount": float(inv.total_amount)})


@payments_bp.get("/business/payments")
@role_required("seller","mechanic")
def business_settings():
    from flask import render_template
    return render_template("business_payments.html")


@payments_bp.route("/api/business/settings",methods=["GET","POST"])
@role_required("seller","mechanic")
@limiter.limit("20 per minute")
def business_profile():
    uid,role=session["user_id"],session["role"]
    shop=business(uid,role)
    if not shop:
        return jsonify(success=False,message="Business profile unavailable"),404
    enabled=bool(current_app.config.get("DIRECT_UPI_ENABLED") and not shop.is_demo)
    if request.method=="POST":
        data=request.get_json() or {}
        if not verify_password(data.get("password",""),db.session.get(User,uid).password_hash):
            return jsonify(success=False,message="Enter your current AutoCare password"),403
        if data.get("action")=="location":
            if not valid_coords(data.get("lat"),data.get("lng")):
                return jsonify(success=False,message="Choose a valid location"),400
            shop.lat,shop.lng=float(data["lat"]),float(data["lng"])
        elif data.get("action") in ("save","remove"):
            profile=MerchantUPI.query.filter_by(user_id=uid).with_for_update().first()
            if Payment.query.filter_by(merchant_user_id=uid,gateway="direct",status="created").first():
                return jsonify(success=False,message="Resolve pending UPI requests before changing your payment account."),409
            consent=db.session.get(DirectUPIConsent,uid)
            if data["action"]=="remove":
                if consent:
                    db.session.delete(consent)
                    db.session.flush()
                if profile:db.session.delete(profile)
            else:
                vpa=str(data.get("vpa","")).strip().lower()
                name=str(data.get("payee","")).strip()
                if len(vpa)>80 or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,62}@[a-z0-9][a-z0-9.-]{1,30}",vpa) or not re.fullmatch(r"[A-Za-z0-9 .&'()-]{2,70}",name):
                    return jsonify(success=False,message="Check your UPI ID and payee name"),400
                profile=profile or MerchantUPI(user_id=uid)
                profile.vpa,profile.payee=vpa,name
                if enabled and data.get("activate") is not True:
                    return jsonify(success=False,message="Confirm real UPI payments before saving."),400
                db.session.add(profile)
                db.session.flush()
                if enabled and not consent:
                    db.session.add(DirectUPIConsent(user_id=uid))
                elif not enabled and consent:
                    db.session.delete(consent)
        else:
            return jsonify(success=False,message="Unknown setting"),400
        db.session.commit()
        return jsonify(success=True,message="Settings saved")
    profile=db.session.get(MerchantUPI,uid)
    live=enabled and db.session.get(DirectUPIConsent,uid) is not None
    pending=[]
    for p in Payment.query.filter_by(merchant_user_id=uid,gateway="direct",status="created").all():
        ctx=get_checkout_context(p.user_id,p.entity_type,p.entity_id)
        pending.append(dict(id=p.id,ref=p.payment_ref,kind=p.entity_type,code=ctx["reference_code"],amount=str(p.amount)))
    return jsonify(success=True,data=dict(lat=shop.lat,lng=shop.lng,live=live,direct_enabled=enabled,pending=pending,
        address=", ".join(filter(None,[shop.store_address if role=="seller" else shop.address,shop.city,shop.pincode])),
        payee=profile.payee if profile else "",vpa=profile.vpa if profile else "",
        image=qr(profile)["png"] if profile and live else None))


@payments_bp.post("/api/business/upi/<int:pid>")
@role_required("seller","mechanic")
@limiter.limit("15 per minute")
def reconcile_upi(pid):
    uid=session["user_id"]
    p=Payment.query.filter_by(id=pid,merchant_user_id=uid,gateway="direct").first()
    if not p:return jsonify(success=False,message="Request not found"),404
    model=TARGETS[p.entity_type]
    obj=model.query.filter_by(id=p.entity_id,user_id=p.user_id).with_for_update(of=model).first()
    p=Payment.query.filter_by(id=pid).populate_existing().with_for_update().first()
    if not obj or recipient(p.entity_type,obj)!=uid or p.status!="created":
        return jsonify(success=False,message="Request is no longer pending"),409
    data=request.get_json() or {}
    if not verify_password(data.get("password",""),db.session.get(User,uid).password_hash):
        return jsonify(success=False,message="Check your AutoCare password"),403
    if data.get("action")=="unpaid":
        p.status="cancelled"
        if p.entity_type=="booking":rewards_service.release_unpaid_reservation(obj.id,p.user_id)
        db.session.commit()
        return jsonify(success=True,message="Request closed without payment")
    if data.get("action")!="received":
        return jsonify(success=False,message="Choose a receipt action"),400
    ref=str(data.get("utr","")).strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{10,32}",ref):
        return jsonify(success=False,message="Enter the transaction reference from your bank statement"),400
    ctx=get_checkout_context(p.user_id,p.entity_type,p.entity_id)
    state=getattr(obj,"status",getattr(obj,"order_status",""))
    if (state in ("Cancelled","Rejected","Cancelled or unavailable","cancelled","refunded")
        or str(obj.payment_status).lower()=="paid" or Decimal(str(ctx["total_amount"]))!=p.amount):
        return jsonify(success=False,message="Payment details changed. Reconcile with the customer."),409
    try:
        p.idempotency_key="upi:"+ref
        p.settlement_status="direct_received"
        p,inv=finalize_payment_and_invoice(p,"upi_"+ref)
    except IntegrityError:
        db.session.rollback()
        return jsonify(success=False,message="Reference already used or payment conflict"),409
    notify_user(p.user_id,"Merchant confirmed your direct UPI payment.","payment","Payment received",f"/api/invoices/{inv.id}/pdf")
    return jsonify(success=True,message="Receipt recorded and invoice generated")
