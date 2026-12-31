import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from flask import Blueprint, current_app, jsonify, redirect, request, session, url_for
from auth_utils import hash_password, log_audit, login_required, sanitize, validate_email, validate_phone, verify_password
from extensions import db, limiter
from models import (
    Address,
    CustomerProfile,
    Garage,
    MechanicProfile,
    NotificationPreference,
    PasswordResetToken,
    SellerProfile,
    User,
)
from services.email_service import send_email
from services.storage_service import save_public_image

auth_bp = Blueprint("auth", __name__)


def _validate_strong_password(pw: str) -> bool:
    if not isinstance(pw, str) or len(pw) < 8 or len(pw.encode("utf-8")) > 72:
        return False
    return bool(
        re.search(r"[A-Z]", pw)
        and re.search(r"[a-z]", pw)
        and re.search(r"[0-9]", pw)
        and re.search(r"[^A-Za-z0-9\s]", pw)
    )


@auth_bp.route("/api/register", methods=["POST"])
@limiter.limit("20 per hour")
def api_register():
    data = request.get_json() or {}
    name = sanitize(data.get("name", ""))
    email = sanitize(data.get("email", "")).lower()
    phone = sanitize(data.get("phone", ""))
    password = data.get("password", "")
    role = sanitize(data.get("role", "customer")).lower()

    if role not in ("customer", "mechanic", "seller"):
        return jsonify({"success": False, "message": "Invalid account role. Choose customer, mechanic, or seller."}), 400
    if not name or not validate_email(email) or not _validate_strong_password(password):
        return jsonify({"success": False, "message": "Valid name, email, and strong password (8+ chars, uppercase, lowercase, number, special char) are required"}), 400
    if phone and not validate_phone(phone):
        return jsonify({"success": False, "message": "Invalid mobile number"}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({"success": False, "message": "An account with this email already exists"}), 409

    if role != "customer":
        from services.location_discovery import valid_coords
        if data.get("lat") is not None or data.get("lng") is not None:
            if not valid_coords(data.get("lat"),data.get("lng")):
                return jsonify(success=False,message="Invalid business coordinates"),400
        prefix = "garage" if role == "mechanic" else "store"
        for suffix in ("name","address"):
            key = prefix + "_" + suffix
            if key in data and not str(data[key] or "").strip():
                return jsonify(success=False,message="Enter your business name and address"),400
    u = User(
        name=name,
        email=email,
        phone=phone,
        address=sanitize(data.get("address", "")),
        password_hash=hash_password(password),
        role=role,
        is_verified=True,
    )
    db.session.add(u)
    db.session.flush()
    db.session.add(NotificationPreference(user_id=u.id))

    if role == "customer":
        db.session.add(CustomerProfile(user_id=u.id))
    elif role == "mechanic":
        gname = sanitize(data.get("garage_name", f"{name}'s AutoCare Garage"))
        gaddr = sanitize(data.get("garage_address", data.get("address", "India")))
        specs = data.get("specializations") or ["General Servicing"]
        if isinstance(specs, str):
            specs = [s.strip() for s in specs.split(",") if s.strip()]
        mp = MechanicProfile(
            user_id=u.id,
            business_reg_number=sanitize(data.get("business_reg_number", "")),
            gst_number=sanitize(data.get("gst_number", "")),
            years_experience=int(data.get("years_experience") or 1),
            specializations_json=json.dumps(specs),
            verification_status="pending",
        )
        db.session.add(mp)
        db.session.flush()
        db.session.add(Garage(
            mechanic_profile_id=mp.id,
            owner_user_id=u.id,
            name=gname,
            address=gaddr,
            city=sanitize(data.get("city", "")),
            state=sanitize(data.get("state", "")),
            pincode=sanitize(data.get("pincode", "")),
            phone=phone,
            email=email,
            lat=float(data["lat"]) if data.get("lat") is not None else None,
            lng=float(data["lng"]) if data.get("lng") is not None else None,
            opening_time=sanitize(data.get("opening_time", "09:00 AM")),
            closing_time=sanitize(data.get("closing_time", "08:00 PM")),
            specializations_json=json.dumps(specs),
            offers_towing=bool(data.get("offers_towing", False)),
            is_available=True,
            is_verified=False,
        ))
    elif role == "seller":
        cats = data.get("product_categories") or []
        if isinstance(cats, str):
            cats = [c.strip() for c in cats.split(",") if c.strip()]
        db.session.add(SellerProfile(
            user_id=u.id,
            store_name=sanitize(data.get("store_name", f"{name} Spares")),
            store_description=sanitize(data.get("store_description", "")),
            store_address=sanitize(data.get("store_address", data.get("address", ""))),
            city=sanitize(data.get("city", "")),
            state=sanitize(data.get("state", "")),
            pincode=sanitize(data.get("pincode", "")),
            lat=float(data["lat"]) if data.get("lat") is not None else None,
            lng=float(data["lng"]) if data.get("lng") is not None else None,
            business_phone=phone,
            business_email=email,
            gst_number=sanitize(data.get("gst_number", "")),
            product_categories_json=json.dumps(cats),
            verification_status="pending",
        ))

    db.session.commit()
    session.clear()
    session["user_id"] = u.id
    session["role"] = u.role
    session["name"] = u.name
    session.permanent = True
    log_audit("user_registered", "user", u.id, {"role": role})

    redir = "/mechanic/dashboard" if u.role == "mechanic" else ("/seller/dashboard" if u.role == "seller" else "/dashboard")
    return jsonify({
        "success": True,
        "message": "Account created successfully! Redirecting to your dashboard...",
        "user": u.to_dict(),
        "data": {"user": u.to_dict(), "redirect": redir},
    }), 201


@auth_bp.route("/api/verify-otp", methods=["POST"])
@limiter.limit("15 per hour")
def api_verify_otp():
    data = request.get_json() or {}
    email = sanitize(data.get("email", "")).lower()
    otp = sanitize(data.get("otp", ""))
    u = User.query.filter_by(email=email).first()
    if not u:
        return jsonify({"success": False, "message": "Account not found"}), 404
    if u.otp_attempts >= 5:
        return jsonify({"success": False, "message": "Too many OTP attempts. Please resend OTP."}), 429
    u.otp_attempts += 1
    if not u.otp_code or u.otp_code != otp:
        db.session.commit()
        return jsonify({"success": False, "message": "Invalid OTP"}), 400
    if u.otp_expires_at and u.otp_expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        db.session.commit()
        return jsonify({"success": False, "message": "OTP expired. Please request a new one."}), 400

    u.is_verified = True
    u.otp_code = None
    u.otp_attempts = 0
    db.session.commit()
    return jsonify({"success": True, "message": "Email verified! You can now log in."})


@auth_bp.route("/api/verify-email/<token>", methods=["GET"])
def api_verify_email_link(token):
    u = User.query.filter_by(email_verify_token=token).first()
    if not u:
        return jsonify({"success": False, "message": "Invalid verification link"}), 400
    u.is_verified = True
    u.email_verify_token = None
    db.session.commit()
    return redirect(url_for("pages.login_page"))


@auth_bp.route("/api/resend-otp", methods=["POST"])
@limiter.limit("5 per hour")
def api_resend_otp():
    data = request.get_json() or {}
    email = sanitize(data.get("email", "")).lower()
    u = User.query.filter_by(email=email).first()
    if not u:
        return jsonify({"success": False, "message": "Account not found"}), 404
    otp = f"{secrets.randbelow(900000) + 100000}"
    u.otp_code = otp
    u.otp_attempts = 0
    u.otp_expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
    db.session.commit()
    send_email(email, "Your new AutoCare OTP", f"OTP: {otp}")
    resp = {"success": True, "message": "New OTP sent"}
    if current_app.config.get("TESTING") or (current_app.config.get("DEBUG") and current_app.config.get("LOCAL_DEMO_MODE")):
        resp["dev_otp"] = otp
    return jsonify(resp)


@auth_bp.route("/api/login", methods=["POST"])
@limiter.limit("30 per hour")
def api_login():
    data = request.get_json() or {}
    email = sanitize(data.get("email", "")).lower()
    password = data.get("password", "")
    remember = bool(data.get("remember", False))

    u = User.query.filter_by(email=email).first()
    if not u or not verify_password(password, u.password_hash):
        return jsonify({"success": False, "message": "Invalid email or password"}), 401
    if not u.is_active:
        return jsonify({"success": False, "message": "Account is suspended or inactive"}), 403

    session.clear()
    session["user_id"] = u.id
    session["role"] = u.role
    session["name"] = u.name
    session.permanent = remember
    log_audit("user_login", "user", u.id)
    redir = "/mechanic/dashboard" if u.role == "mechanic" else ("/seller/dashboard" if u.role == "seller" else "/dashboard")
    return jsonify({
        "success": True,
        "message": "Login successful",
        "user": u.to_dict(),
        "data": {"user": u.to_dict(), "redirect": redir},
    })


@auth_bp.route("/api/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"success": True, "message": "Logged out"})


@auth_bp.route("/api/me", methods=["GET"])
def api_me():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"logged_in": False, "user": None})
    u = db.session.get(User, uid)
    if not u:
        session.clear()
        return jsonify({"logged_in": False, "user": None})
    return jsonify({"logged_in": True, "user": u.to_dict()})


@auth_bp.route("/api/forgot-password", methods=["POST"])
@limiter.limit("5 per hour")
def api_forgot_password():
    data = request.get_json() or {}
    email = sanitize(data.get("email", "")).lower()
    u = User.query.filter_by(email=email).first()
    if not u:
        return jsonify({"success": True, "message": "If an account exists for that email, a password reset link has been sent."})
    PasswordResetToken.query.filter_by(user_id=u.id, used=False).update({"used": True})
    tok = secrets.token_urlsafe(32)
    db.session.add(PasswordResetToken(
        user_id=u.id, token=tok, expires_at=datetime.now(timezone.utc) + timedelta(minutes=30)
    ))
    db.session.commit()
    reset_url = url_for("pages.reset_password_page", token=tok, _external=True)
    send_email(email, "AutoCare Express – Reset Your Password", f"Click this link to reset your password (valid 30 mins):\n{reset_url}")
    resp = {"success": True, "message": "If an account exists for that email, a password reset link has been sent."}
    if current_app.config.get("TESTING") or (current_app.config.get("DEBUG") and current_app.config.get("LOCAL_DEMO_MODE")):
        resp["dev_reset_link"] = reset_url
        resp["dev_reset_token"] = tok
    return jsonify(resp)


@auth_bp.route("/api/reset-password", methods=["POST"])
def api_reset_password():
    data = request.get_json() or {}
    tok = sanitize(data.get("token", ""))
    new_pw = data.get("new_password", "")
    confirm_pw = data.get("confirm_password", new_pw)
    if new_pw != confirm_pw:
        return jsonify({"success": False, "message": "Passwords do not match"}), 400
    if not _validate_strong_password(new_pw):
        return jsonify({"success": False, "message": "Password must be 8+ chars with uppercase, lowercase, number, and special character"}), 400
    rec = PasswordResetToken.query.filter_by(token=tok, used=False).first()
    if not rec or rec.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        return jsonify({"success": False, "message": "Invalid or expired reset link"}), 400
    u = db.session.get(User, rec.user_id)
    u.password_hash = hash_password(new_pw)
    PasswordResetToken.query.filter_by(user_id=u.id, used=False).update({"used": True})
    db.session.commit()
    return jsonify({"success": True, "message": "Password updated successfully. Please sign in.", "redirect": "/login"})


@auth_bp.route("/api/profile", methods=["GET"])
@login_required
def api_get_profile():
    u = db.session.get(User, session["user_id"])
    return jsonify({"success": True, "data": u.to_dict()})


@auth_bp.route("/api/profile", methods=["PUT"])
@login_required
def api_update_profile():
    u = db.session.get(User, session["user_id"])
    data = request.get_json() or {}
    if data.get("name"):
        u.name = sanitize(data["name"])
        session["name"] = u.name
    if "phone" in data:
        phone = sanitize(data["phone"])
        if phone and not validate_phone(phone):
            return jsonify(success=False, message="Invalid mobile number"), 400
        if phone != u.phone:
            pref = NotificationPreference.query.filter_by(user_id=u.id).first()
            if pref:
                pref.sms_enabled = False
        u.phone = phone
    if "address" in data:
        u.address = sanitize(data["address"])
    db.session.commit()
    return jsonify({"success": True, "message": "Profile updated", "data": u.to_dict()})


@auth_bp.route("/api/profile/photo", methods=["POST"])
@login_required
def api_profile_photo():
    f = request.files.get("photo")
    try:
        rel = save_public_image(f, subdir="profiles", max_mb=4)
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400
    u = db.session.get(User, session["user_id"])
    u.profile_photo = f"/{rel}"
    db.session.commit()
    return jsonify({"success": True, "photo_url": u.profile_photo})


@auth_bp.route("/api/profile/change-password", methods=["POST"])
@login_required
def api_change_password():
    u = db.session.get(User, session["user_id"])
    data = request.get_json() or {}
    if not verify_password(data.get("current_password", ""), u.password_hash):
        return jsonify({"success": False, "message": "Current password is incorrect"}), 400
    new_pw = data.get("new_password", "")
    if not _validate_strong_password(new_pw):
        return jsonify({"success": False, "message": "New password must be 8+ chars with uppercase, lowercase, number, and special character"}), 400
    u.password_hash = hash_password(new_pw)
    db.session.commit()
    return jsonify({"success": True, "message": "Password changed successfully"})


@auth_bp.route("/api/profile/preferences", methods=["GET", "PUT"])
@login_required
def api_update_preferences():
    data = request.get_json(silent=True) or {}
    pref = NotificationPreference.query.filter_by(user_id=session["user_id"]).first()
    if not pref:
        pref = NotificationPreference(user_id=session["user_id"])
        db.session.add(pref)
    if request.method == "GET":
        return jsonify(success=True, data={"email_enabled": pref.email_enabled is not False, "sms_enabled": bool(pref.sms_enabled), "sms_available": bool(current_app.config.get("NOTIFICATION_SMS_ENABLED") and all(current_app.config.get(k) for k in ("TWILIO_SID","TWILIO_TOKEN","TWILIO_FROM")))})
    if "sms_enabled" in data:
        from services.sms_service import normalize_indian_mobile
        user = db.session.get(User, session["user_id"])
        if data["sms_enabled"] is True and not normalize_indian_mobile(user.phone):
            return jsonify(success=False, message="Save a valid Indian mobile number before enabling SMS."), 400
        pref.sms_enabled = data["sms_enabled"] is True
    if "email_enabled" in data:
        pref.email_enabled = bool(data["email_enabled"])
    if "in_app_enabled" in data:
        pref.in_app_enabled = bool(data["in_app_enabled"])
    if "browser_push_enabled" in data:
        pref.browser_push_enabled = bool(data["browser_push_enabled"])
    db.session.commit()
    return jsonify({"success": True, "message": "Preferences saved"})


@auth_bp.route("/api/account/delete-request", methods=["POST"])
@login_required
def api_account_delete_request():
    u = db.session.get(User, session["user_id"])
    data = request.get_json() or {}
    u.deletion_requested = True
    u.deletion_reason = sanitize(data.get("reason", ""))
    db.session.commit()
    log_audit("account_deletion_requested", "user", u.id)
    return jsonify({"success": True, "message": "Account deletion request recorded."})


@auth_bp.route("/api/addresses", methods=["GET"])
@login_required
def api_list_addresses():
    rows = Address.query.filter_by(user_id=session["user_id"]).all()
    return jsonify({"success": True, "data": [a.to_dict() for a in rows]})


@auth_bp.route("/api/addresses", methods=["POST"])
@login_required
def api_add_address():
    data = request.get_json() or {}
    a = Address(
        user_id=session["user_id"],
        label=sanitize(data.get("label", "Home")),
        recipient_name=sanitize(data.get("recipient_name", "")),
        phone=sanitize(data.get("phone", "")),
        line1=sanitize(data.get("line1", "")),
        line2=sanitize(data.get("line2", "")),
        city=sanitize(data.get("city", "")),
        state=sanitize(data.get("state", "")),
        pincode=sanitize(data.get("pincode", "")),
    )
    if not a.line1 or not a.city or not a.pincode:
        return jsonify({"success": False, "message": "Address line, city, and pincode are required"}), 400
    db.session.add(a)
    db.session.commit()
    return jsonify({"success": True, "data": a.to_dict()}), 201


@auth_bp.route("/api/addresses/<int:aid>", methods=["DELETE"])
@login_required
def api_delete_address(aid):
    a = Address.query.filter_by(id=aid, user_id=session["user_id"]).first()
    if not a:
        return jsonify({"success": False, "message": "Address not found"}), 404
    db.session.delete(a)
    db.session.commit()
    return jsonify({"success": True, "message": "Address deleted"})
