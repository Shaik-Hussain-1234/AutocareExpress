"""Cashfree hosted checkout, server-authoritative payment verification. No card data handled."""
import base64
import hashlib
import hmac
from decimal import Decimal, InvalidOperation
import re
import requests
from flask import current_app
from models import Payment

API_VERSION="2025-01-01"

def configured():
    c=current_app.config
    return bool(c.get("CASHFREE_APP_ID") and c.get("CASHFREE_SECRET_KEY") and c.get("PAYMENT_MODE") in ("test","live"))

def _request(method,path,mode,**kw):
    c=current_app.config
    if not configured() or mode!=c.get("PAYMENT_MODE"):raise ValueError("Cashfree keys/mode not configured for this attempt.")
    url=("https://sandbox.cashfree.com/pg" if mode=="test" else "https://api.cashfree.com/pg")+path
    try:
        response=requests.request(method,url,headers={"x-api-version":API_VERSION,"x-client-id":c["CASHFREE_APP_ID"],"x-client-secret":c["CASHFREE_SECRET_KEY"],"accept":"application/json","Content-Type":"application/json"},timeout=12,**kw)
        response.raise_for_status()
        return response.json()
    except (requests.RequestException,ValueError):
        current_app.logger.warning("Cashfree API request failed")
        raise ValueError("Cashfree unavailable. Check credentials and domain settings or retry the same payment.")

def _path(order_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,45}",str(order_id)):raise ValueError("Invalid Cashfree order reference.")
    return "/orders/"+str(order_id)

def create_order(ref,amount,customer,user_id,mode):
    phone=re.sub(r"\D","",str(customer.get("phone") or ""))
    if len(phone)==12 and phone.startswith("91"):phone=phone[2:]
    if not re.fullmatch(r"[6-9][0-9]{9}",phone):raise ValueError("Save a valid Indian mobile number in your profile before paying with Cashfree.")
    payload={"order_id":ref,"order_amount":float(amount),"order_currency":"INR","customer_details":{"customer_id":f"autocare_{user_id}","customer_phone":phone}}
    base=current_app.config.get("PUBLIC_BASE_URL","")
    if base.startswith("https://"):payload["order_meta"]={"notify_url":base+"/api/webhooks/cashfree"}
    order=_request("POST","/orders",mode,json=payload)
    if order.get("order_id")!=ref or not order.get("payment_session_id"):raise ValueError("Cashfree did not return a valid checkout session.")
    return order

def get_order(order_id,mode):
    return _request("GET",_path(order_id),mode)

def _amount_is(value,expected):
    try:return Decimal(str(value))==Decimal(str(expected))
    except (InvalidOperation,ValueError,TypeError):return False

def verify_paid(pay):
    mode="test" if pay.is_test_mode else "live"
    order=get_order(pay.gateway_order_id,mode)
    if (order.get("order_id")!=pay.gateway_order_id or order.get("order_status")!="PAID"
            or order.get("order_currency")!="INR" or not _amount_is(order.get("order_amount"),pay.amount)):
        return None
    payments=_request("GET",_path(pay.gateway_order_id)+"/payments",mode)
    for row in payments if isinstance(payments,list) else []:
        if row.get("order_id")!=pay.gateway_order_id or row.get("payment_status")!="SUCCESS" or row.get("payment_currency")!="INR" or not _amount_is(row.get("payment_amount"),pay.amount):continue
        if not row.get("cf_payment_id"):continue
        payment_id="cf_"+str(row["cf_payment_id"])
        if not Payment.query.filter(Payment.gateway_payment_id==payment_id,Payment.id!=pay.id).first():return payment_id
    return None

def valid_webhook(raw,timestamp,signature):
    secret=current_app.config.get("CASHFREE_SECRET_KEY","")
    if not secret or not timestamp or not signature:return False
    digest=hmac.new(secret.encode(),timestamp.encode()+raw,hashlib.sha256).digest()
    return hmac.compare_digest(base64.b64encode(digest).decode(),signature)
