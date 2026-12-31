import base64
import io
from urllib.parse import urlencode, quote
import qrcode
from flask import current_app
from extensions import db
from models import DirectUPIConsent, MerchantUPI, Order, ServiceBooking, TowingRequest, SellerProfile, Garage

TARGETS = {"order": Order, "booking": ServiceBooking, "towing": TowingRequest}


def business(uid, role):
    if role == "seller":
        return SellerProfile.query.filter_by(user_id=uid).first()
    if role == "mechanic":
        return Garage.query.filter_by(owner_user_id=uid,is_active=True).first()


def recipient(kind, obj):
    if kind == "order":
        sellers = {item.seller_id for item in obj.items}
        return sellers.pop() if len(sellers)==1 else None
    return obj.garage.owner_user_id if obj.garage else None


def profile_for(kind, obj):
    uid = recipient(kind, obj)
    if not uid or uid == obj.user_id or not current_app.config.get("DIRECT_UPI_ENABLED"):
        return None
    shop = business(uid, "seller" if kind=="order" else "mechanic")
    if shop and not shop.is_demo and db.session.get(DirectUPIConsent,uid):
        return db.session.get(MerchantUPI, uid)


def qr(profile, payment=None):
    fields = {"pa":profile.vpa, "pn":profile.payee, "cu":"INR"}
    if payment:
        fields.update(am=format(payment.amount,".2f"), tr=payment.payment_ref,
                      tn="AutoCare "+payment.payment_ref)
    uri = "upi://pay?" + urlencode(fields,quote_via=quote)
    stream = io.BytesIO()
    qrcode.make(uri).save(stream,format="PNG")
    return {"uri":uri,"png":"data:image/png;base64,"+base64.b64encode(stream.getvalue()).decode(),
            "payee":profile.payee,"vpa":profile.vpa}
