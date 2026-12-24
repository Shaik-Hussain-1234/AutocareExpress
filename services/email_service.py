import smtplib
import requests
from email.mime.text import MIMEText
from flask import current_app


def send_email(to_email: str, subject: str, body: str) -> bool:
    server = current_app.config.get("MAIL_SERVER")
    user = current_app.config.get("MAIL_USERNAME")
    pwd = current_app.config.get("MAIL_PASSWORD")
    sender = current_app.config.get("MAIL_SENDER") or user

    if current_app.config.get("TESTING"):
        return False
    api_key = current_app.config.get("BREVO_API_KEY")
    if api_key and sender:
        try:
            response = requests.post("https://api.brevo.com/v3/smtp/email",
                headers={"api-key": api_key, "accept": "application/json"},
                json={"sender": {"name": "AutoCare Express", "email": sender},
                      "to": [{"email": to_email}], "subject": subject, "textContent": body},
                timeout=6)
            return response.status_code == 201 and bool(response.json().get("messageId"))
        except Exception:
            current_app.logger.warning("Email API submission failed.")
            return False
    if not server or not user or not pwd:
        current_app.logger.info("Email not sent: SMTP integration disabled or not configured.")
        return False

    try:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = to_email
        with smtplib.SMTP(server, current_app.config.get("MAIL_PORT", 587), timeout=10) as s:
            import ssl
            s.starttls(context=ssl.create_default_context())
            s.login(user, pwd)
            s.sendmail(sender, [to_email], msg.as_string())
        return True
    except Exception as exc:
        current_app.logger.warning("SMTP send failed.")
        return False
