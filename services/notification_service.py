from datetime import datetime, timedelta, timezone
import re
from flask import current_app
from extensions import db
from models import Notification, NotificationPreference, User, Vehicle
from services.email_service import send_email
from services.sms_service import send_sms


def notify_user(user_id: int, message: str, category: str = "system", title: str = "AutoCare Update", link_url: str = None, external: bool = True):
    if not user_id:
        return None
    n = Notification(user_id=user_id, title=title, message=message, category=category, link_url=link_url)
    db.session.add(n)
    db.session.commit()  # Persist in-app before optional provider calls.
    if not external:
        return n
    pref = NotificationPreference.query.filter_by(user_id=user_id).first()
    u = db.session.get(User, user_id)
    if not u:
        return n
    base = current_app.config.get("PUBLIC_BASE_URL", "")
    url = base + link_url if base.startswith("https://") and link_url and link_url.startswith("/") and not link_url.startswith("//") else ""
    if (pref is None or pref.email_enabled) and u.email:
        body = f"Hello {u.name},\n\n{message}" + (f"\n\nView details: {url}" if url else "") + "\n\nAutoCare Express"
        if not send_email(u.email, f"AutoCare Express: {title}", body):
            current_app.logger.info("Email not submitted for notification %s", n.id)
    if pref and pref.sms_enabled and u.phone and category in ("booking", "order", "payment", "towing"):
        # SMS is intentionally brief; authenticated dashboard holds private details.
        reference = re.search(r"\b(?:BK|ORD|TW)-[A-Z0-9]+\b", message, flags=re.I)
        identifier = f" ({reference.group(0)})" if reference else ""
        sms = f"AutoCare Express: {title}{identifier}. Sign in to view details."
        if not send_sms(u.phone, sms):
            current_app.logger.info("SMS not submitted for notification %s", n.id)
    return n


def run_scheduled_expiry_and_maintenance_reminders():
    from services.maintenance_engine import compute_predictions
    today=datetime.now(timezone.utc).date(); cutoff=(today+timedelta(days=30)).isoformat()
    def once(v,title,message):
        if Notification.query.filter_by(user_id=v.user_id,title=title,message=message).filter(Notification.created_at>=datetime.combine(today,datetime.min.time())).first():return
        notify_user(v.user_id,message,"expiry",title,f"/vehicles/{v.id}")
    for v in Vehicle.query.filter_by(is_active=True).all():
        for name,expiry in (("Insurance",v.insurance_expiry),("PUC",v.puc_expiry)):
            if expiry and today.isoformat() <= expiry <= cutoff:
                once(v,f"{name} expiry reminder",f"{name} for {v.brand} {v.model} ({v.reg_number}) expires on {expiry}.")
        urgent=[p["title"] for p in compute_predictions(v.id) if p["status"]=="red"]
        if urgent:once(v,"Maintenance due",f"{v.brand} {v.model} ({v.reg_number}): check {', '.join(urgent)}.")
