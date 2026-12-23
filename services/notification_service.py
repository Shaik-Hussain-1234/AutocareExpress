from datetime import datetime, timedelta, timezone
from extensions import db
from models import Notification, NotificationPreference, User, Vehicle
from services.email_service import send_email


def notify_user(user_id: int, message: str, category: str = "system", title: str = "AutoCare Update", link_url: str = None):
    if not user_id:
        return None
    n = Notification(
        user_id=user_id,
        title=title,
        message=message,
        category=category,
        link_url=link_url,
    )
    db.session.add(n)
    pref = NotificationPreference.query.filter_by(user_id=user_id).first()
    if pref and pref.email_enabled:
        u = db.session.get(User, user_id)
        if u and u.email:
            send_email(u.email, f"AutoCare Express: {title}", message)
    db.session.commit()
    return n


def run_scheduled_expiry_and_maintenance_reminders():
    today = datetime.now(timezone.utc).date()
    warn_cutoff = (today + timedelta(days=30)).isoformat()
    vehicles = Vehicle.query.filter_by(is_active=True).all()
    for v in vehicles:
        if v.insurance_expiry and v.insurance_expiry <= warn_cutoff:
            notify_user(v.user_id, f"Insurance for {v.brand} {v.model} ({v.reg_number}) expires on {v.insurance_expiry}.", "expiry", "Insurance Expiry Reminder", f"/vehicles/{v.id}")
        if v.puc_expiry and v.puc_expiry <= warn_cutoff:
            notify_user(v.user_id, f"PUC for {v.brand} {v.model} ({v.reg_number}) expires on {v.puc_expiry}.", "expiry", "PUC Expiry Reminder", f"/vehicles/{v.id}")
