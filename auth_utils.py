import html
import json
import re
import secrets
from functools import wraps

import bcrypt
from flask import jsonify, redirect, request, session, url_for

from extensions import db


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    if not plain or not hashed:
        return False
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def sanitize(val: str) -> str:
    if val is None:
        return ""
    return html.escape(str(val).strip(), quote=False)


def slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "").lower()).strip("-")
    return s or secrets.token_hex(4)


def generate_code(prefix: str = "AC") -> str:
    return f"{prefix}-{secrets.token_hex(4).upper()}"


def validate_email(email: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email or ""))


def validate_phone(phone: str) -> bool:
    digits = re.sub(r"\D", "", phone or "")
    return 10 <= len(digits) <= 13


def validate_reg_number(reg: str) -> bool:
    cleaned = re.sub(r"\s+", "", (reg or "").upper())
    return bool(re.match(r"^[A-Z]{2}[0-9]{1,2}[A-Z]{0,3}[0-9]{1,4}$", cleaned))


def _session_valid():
    from models import User
    uid=session.get("user_id")
    u=db.session.get(User,uid) if uid else None
    if not u or not u.is_active or u.role != session.get("role"):
        session.clear();return False
    return True

def login_required(fn):
    @wraps(fn)
    def decorated(*args, **kwargs):
        if not _session_valid():
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "Authentication required"}), 401
            return redirect(url_for("pages.login_page"))
        return fn(*args, **kwargs)

    return decorated


def role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def decorated(*args, **kwargs):
            if not _session_valid():
                if request.path.startswith("/api/"):
                    return jsonify({"success": False, "message": "Authentication required"}), 401
                return redirect(url_for("pages.login_page"))
            if session.get("role") not in roles:
                if request.path.startswith("/api/"):
                    return jsonify({"success": False, "message": "Access forbidden for your role"}), 403
                return redirect(url_for("pages.dashboard_redirect"))
            return fn(*args, **kwargs)

        return decorated

    return decorator


def log_audit(action: str, entity_type: str = None, entity_id: int = None, details: dict = None):
    from models import AuditLog

    try:
        db.session.add(AuditLog(
            user_id=session.get("user_id"),
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details_json=json.dumps(details or {}),
            ip_address=request.remote_addr if request else None,
        ))
        db.session.commit()
    except Exception:
        db.session.rollback()
