"""
notifications_service.py – Notification System (Dev/Demo Mode)
AutoCare Express – Advanced Automotive Service Platform

In development/demo mode (default), all notifications are logged to the console
and saved to the database. No real emails or SMS are sent.

To enable real email: set NOTIFICATION_DEV_MODE=False and configure SMTP settings.
To enable real SMS: set TWILIO_SID, TWILIO_TOKEN, TWILIO_FROM in .env
"""

import os
import logging
from datetime import datetime
from models import get_db

logger = logging.getLogger("autocare.notifications")

DEV_MODE = os.getenv("NOTIFICATION_DEV_MODE", "true").lower() == "true"

# ─── Email ─────────────────────────────────────────────────────────────────────

def send_email(to_email, subject, html_body, user_name=""):
    """
    Send an email notification.
    In dev mode: logs to console only.
    In prod mode: sends via SMTP.
    """
    if DEV_MODE:
        logger.info(f"[EMAIL-DEV] To: {to_email} | Subject: {subject}")
        logger.info(f"[EMAIL-DEV] Body preview: {html_body[:200]}...")
        print(f"\n{'='*60}")
        print(f"📧 EMAIL NOTIFICATION (DEV MODE)")
        print(f"To:      {to_email}")
        print(f"Subject: {subject}")
        print(f"{'='*60}\n")
        return True

    try:
        import smtplib
        from email.mime.multipart import MIMEMultipart
        from email.mime.text import MIMEText

        MAIL_SERVER   = os.getenv("MAIL_SERVER", "smtp.gmail.com")
        MAIL_PORT     = int(os.getenv("MAIL_PORT", "587"))
        MAIL_USERNAME = os.getenv("MAIL_USERNAME", "")
        MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
        MAIL_FROM     = os.getenv("MAIL_FROM", MAIL_USERNAME)

        if not MAIL_USERNAME or not MAIL_PASSWORD:
            logger.warning("Email credentials not configured; skipping email send.")
            return False

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"]    = f"AutoCare Express <{MAIL_FROM}>"
        msg["To"]      = to_email
        msg.attach(MIMEText(html_body, "html"))

        with smtplib.SMTP(MAIL_SERVER, MAIL_PORT) as server:
            server.ehlo()
            server.starttls()
            server.login(MAIL_USERNAME, MAIL_PASSWORD)
            server.sendmail(MAIL_FROM, to_email, msg.as_string())

        logger.info(f"Email sent to {to_email}: {subject}")
        return True
    except Exception as e:
        logger.error(f"Email send failed to {to_email}: {e}")
        return False


# ─── SMS ───────────────────────────────────────────────────────────────────────

def send_sms(to_phone, message):
    """
    Send an SMS notification.
    In dev mode: logs to console only.
    In prod mode: sends via Twilio.
    """
    if DEV_MODE:
        logger.info(f"[SMS-DEV] To: {to_phone} | Message: {message}")
        print(f"\n{'='*60}")
        print(f"📱 SMS NOTIFICATION (DEV MODE)")
        print(f"To:  {to_phone}")
        print(f"Msg: {message}")
        print(f"{'='*60}\n")
        return True

    try:
        from twilio.rest import Client
        TWILIO_SID   = os.getenv("TWILIO_SID", "")
        TWILIO_TOKEN = os.getenv("TWILIO_TOKEN", "")
        TWILIO_FROM  = os.getenv("TWILIO_FROM", "")

        if not TWILIO_SID or not TWILIO_TOKEN:
            logger.warning("Twilio credentials not configured; skipping SMS send.")
            return False

        client = Client(TWILIO_SID, TWILIO_TOKEN)
        client.messages.create(body=message, from_=TWILIO_FROM, to=to_phone)
        logger.info(f"SMS sent to {to_phone}")
        return True
    except Exception as e:
        logger.error(f"SMS send failed to {to_phone}: {e}")
        return False


# ─── In-App + DB Notifications ────────────────────────────────────────────────

def save_notification(user_id, message, notif_type="info", channel="in_app"):
    """Save a notification to the database (always, regardless of dev mode)."""
    db = get_db()
    try:
        db.execute(
            """INSERT INTO notifications (user_id, message, type, channel)
               VALUES (?, ?, ?, ?)""",
            (user_id, message, notif_type, channel)
        )
        db.commit()
    except Exception as e:
        logger.error(f"Failed to save notification for user {user_id}: {e}")
        db.rollback()
    finally:
        db.close()


def notify_user(user_id, message, notif_type="info", subject=None, email=None, phone=None):
    """
    Send a notification through all configured channels for the user.
    Always saves to DB; conditionally sends email/SMS based on user preferences.
    """
    # Always save in-app notification
    save_notification(user_id, message, notif_type, "in_app")

    # Check user preferences
    db = get_db()
    try:
        pref = db.execute(
            "SELECT * FROM notification_preferences WHERE user_id=?", (user_id,)
        ).fetchone()
        email_ok = pref["email_enabled"] if pref else True
        sms_ok   = pref["sms_enabled"]   if pref else False
        user     = db.execute("SELECT name, email, phone FROM users WHERE id=?", (user_id,)).fetchone()
    finally:
        db.close()

    if not user:
        return

    to_email = email or user["email"]
    to_phone = phone or user["phone"]
    name     = user["name"]

    if email_ok and to_email and subject:
        html = build_email_html(name, message, subject)
        send_email(to_email, subject or "AutoCare Express Notification", html, name)

    if sms_ok and to_phone:
        send_sms(to_phone, f"AutoCare Express: {message}")


def build_email_html(name, message, subject):
    """Build a simple HTML email template."""
    return f"""
<!DOCTYPE html>
<html>
<head><meta charset="UTF-8"></head>
<body style="font-family:Arial,sans-serif;background:#f4f4f4;padding:20px">
  <div style="max-width:600px;margin:0 auto;background:white;border-radius:12px;overflow:hidden">
    <div style="background:#0B1220;padding:24px;text-align:center">
      <h1 style="color:#00C2FF;margin:0;font-size:24px">🚗 AutoCare Express</h1>
      <p style="color:#94A3B8;margin:4px 0 0">Your Intelligent Vehicle Service Platform</p>
    </div>
    <div style="padding:32px">
      <h2 style="color:#1E293B">{subject}</h2>
      <p style="color:#334155;line-height:1.6">Dear {name},</p>
      <p style="color:#334155;line-height:1.6">{message}</p>
      <div style="margin:24px 0;padding:16px;background:#F0F9FF;border-left:4px solid #00C2FF;border-radius:4px">
        <p style="color:#0369A1;margin:0">Visit your dashboard for more details and to schedule a service.</p>
      </div>
      <a href="http://127.0.0.1:5000" style="display:inline-block;padding:12px 24px;background:#00C2FF;color:#000;text-decoration:none;border-radius:8px;font-weight:bold">
        Open AutoCare Express →
      </a>
    </div>
    <div style="padding:16px;background:#F8FAFC;text-align:center">
      <p style="color:#94A3B8;font-size:12px;margin:0">© 2024 AutoCare Express | support@autocare.in</p>
      <p style="color:#94A3B8;font-size:12px;margin:4px 0">This is an automated message. Please do not reply.</p>
    </div>
  </div>
</body>
</html>
"""


# ─── Maintenance Alert Checker ────────────────────────────────────────────────

def check_and_send_maintenance_alerts():
    """
    Scan all active vehicles and send maintenance reminders for components
    that are due-soon or overdue. Avoid duplicate notifications by checking
    if a similar notification was sent in the last 7 days.
    """
    from maintenance import get_all_maintenance_alerts, STATUS_OVERDUE, STATUS_DUE_SOON

    logger.info("Running maintenance alert check...")
    alerts = get_all_maintenance_alerts()
    sent_count = 0

    db = get_db()
    for alert in alerts:
        user_id = None
        db2 = get_db()
        try:
            user = db2.execute(
                "SELECT id FROM users WHERE email=?", (alert["email"],)
            ).fetchone()
            if user:
                user_id = user["id"]
        finally:
            db2.close()

        if not user_id:
            continue

        for item in alert["critical_items"]:
            # Check for recent duplicate notification
            recent = db.execute(
                """SELECT id FROM notifications
                   WHERE user_id=? AND message LIKE ? AND
                         created_at > datetime('now', '-7 days')""",
                (user_id, f"%{item['display_name']}%")
            ).fetchone()
            if recent:
                continue  # Skip duplicate

            status_word = "⚠️ Overdue" if item["status"] == STATUS_OVERDUE else "🔔 Due Soon"
            msg = (
                f"{status_word}: {item['display_name']} maintenance for your "
                f"{alert['vehicle']} ({alert['reg_number']}). "
            )
            if item.get("km_remaining") is not None:
                msg += f"Due in {item['km_remaining']:,} km. "
            if item.get("days_remaining") is not None:
                msg += f"Or in {item['days_remaining']} days."

            subject = f"AutoCare Express – {item['display_name']} Maintenance Reminder"
            notify_user(user_id, msg, "maintenance", subject=subject)
            sent_count += 1

    db.close()
    logger.info(f"Maintenance alerts sent: {sent_count}")
    return sent_count
