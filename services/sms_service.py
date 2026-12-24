"""Optional transactional SMS transport. Provider acceptance is not handset delivery."""
import re
import requests
from flask import current_app


def normalize_indian_mobile(phone):
    number = re.sub(r"[\s()-]", "", phone or "")
    if re.fullmatch(r"[6-9][0-9]{9}", number):
        return "+91" + number
    if re.fullmatch(r"(?:\+91|91)[6-9][0-9]{9}", number):
        return "+" + number.lstrip("+")
    return None


def send_sms(phone, message):
    cfg = current_app.config
    number = normalize_indian_mobile(phone)
    sid, token, sender = (cfg.get(k) for k in ("TWILIO_SID", "TWILIO_TOKEN", "TWILIO_FROM"))
    if cfg.get("TESTING") or not cfg.get("NOTIFICATION_SMS_ENABLED") or not number or not all((sid, token, sender)):
        return False
    allowed = {normalize_indian_mobile(n) for n in cfg.get("SMS_ALLOWED_RECIPIENTS", "").split(",") if n.strip()}
    if allowed and number not in allowed:
        return False
    try:
        response = requests.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            auth=(sid, token), data={"To": number, "From": sender, "Body": message}, timeout=6)
        return response.status_code == 201 and bool(response.json().get("sid"))
    except Exception:
        current_app.logger.warning("SMS submission failed")
        return False
