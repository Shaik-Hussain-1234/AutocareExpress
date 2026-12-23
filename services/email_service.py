import smtplib
from email.mime.text import MIMEText
from flask import current_app


def send_email(to_email: str, subject: str, body: str) -> bool:
    server = current_app.config.get("MAIL_SERVER")
    user = current_app.config.get("MAIL_USERNAME")
    pwd = current_app.config.get("MAIL_PASSWORD")
    sender = current_app.config.get("MAIL_SENDER", "noreply@autocare-express.in")

    if not server or not user or not pwd:
        current_app.logger.info(f"[DEV EMAIL] To={to_email} | Subject={subject} | Body={body[:160]}")
        return True

    try:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = to_email
        with smtplib.SMTP(server, current_app.config.get("MAIL_PORT", 587), timeout=10) as s:
            s.starttls()
            s.login(user, pwd)
            s.sendmail(sender, [to_email], msg.as_string())
        return True
    except Exception as exc:
        current_app.logger.warning(f"SMTP send failed: {exc}")
        return False
