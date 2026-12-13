import os
import io
import csv
import json
import bcrypt
from datetime import datetime
from flask import (
    Flask, request, jsonify, session, send_file,
    render_template, redirect, url_for
)
from werkzeug.utils import secure_filename
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

from config import config
from models import get_db, init_db
from logger import setup_logger
from utils import (
    login_required, admin_required,
    generate_otp, otp_expiry, is_otp_valid,
    generate_tracking_code, generate_transaction_id,
    validate_email, validate_password, validate_phone,
    sanitize, recommend_service, chatbot_reply,
    generate_reset_token
)
from maintenance import compute_predictions, calculate_health_score, get_service_history, get_all_maintenance_alerts
from notifications_service import notify_user, save_notification, check_and_send_maintenance_alerts

# ── App setup ─────────────────────────────────────────────────────────────────

app = Flask(__name__)
env = os.getenv("FLASK_ENV", "development")
app.config.from_object(config.get(env, config["default"]))
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
logger = setup_logger(app)

limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=["200 per hour"],
    storage_uri="memory://"
)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


# ── Error handlers ────────────────────────────────────────────────────────────

@app.errorhandler(404)
def not_found(e):
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "message": "Resource not found"}), 404
    return render_template("404.html"), 404

@app.errorhandler(403)
def forbidden(e):
    return jsonify({"success": False, "message": "Forbidden"}), 403

@app.errorhandler(500)
def server_error(e):
    logger.error(f"Server error: {e}")
    return jsonify({"success": False, "message": "Internal server error"}), 500


# ── Page routes ───────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/register")
def register_page():
    return render_template("register.html")

@app.route("/login")
def login_page():
    return render_template("login.html")

@app.route("/otp")
def otp_page():
    return render_template("otp.html")

@app.route("/forgot-password")
def forgot_page():
    return render_template("forgot.html")

@app.route("/dashboard")
@login_required
def dashboard_page():
    return render_template("dashboard.html")

@app.route("/profile")
@login_required
def profile_page():
    return render_template("profile.html")

@app.route("/vehicles")
@login_required
def vehicles_page():
    return render_template("vehicles.html")

@app.route("/vehicles/<int:vid>/maintenance")
@login_required
def maintenance_page(vid):
    return render_template("maintenance.html", vehicle_id=vid)

@app.route("/damage-analyzer")
@login_required
def damage_page():
    return render_template("damage_analyzer.html")

@app.route("/booking")
def booking_page():
    return render_template("booking.html")

@app.route("/tracking")
def tracking_page():
    return render_template("tracking.html")

@app.route("/parts")
def parts_page():
    return render_template("parts.html")

@app.route("/cart")
def cart_page():
    return render_template("cart.html")

@app.route("/payment")
def payment_page():
    return render_template("payment.html")

@app.route("/orders")
def orders_page():
    return render_template("orders.html")

@app.route("/reviews")
def reviews_page():
    return render_template("reviews.html")

@app.route("/admin")
def admin_page():
    return render_template("admin.html")

@app.route("/service-centers")
def service_centers_page():
    return render_template("service_centers.html")


# ── Auth APIs ─────────────────────────────────────────────────────────────────

@app.route("/api/register", methods=["POST"])
@limiter.limit("10 per hour")
def api_register():
    data     = request.get_json() or {}
    name     = sanitize(data.get("name", ""))
    email    = sanitize(data.get("email", ""))
    phone    = sanitize(data.get("phone", ""))
    address  = sanitize(data.get("address", ""))
    pwd      = data.get("password", "")
    confirm  = data.get("confirm_password", "")

    if not name or not email or not pwd:
        return jsonify({"success": False, "message": "Name, email and password are required"}), 400
    if not validate_email(email):
        return jsonify({"success": False, "message": "Invalid email address"}), 400
    if phone and not validate_phone(phone):
        return jsonify({"success": False, "message": "Mobile number must be 10 digits"}), 400
    if pwd != confirm:
        return jsonify({"success": False, "message": "Passwords do not match"}), 400
    ok, msg = validate_password(pwd)
    if not ok:
        return jsonify({"success": False, "message": msg}), 400

    hashed = bcrypt.hashpw(pwd.encode(), bcrypt.gensalt()).decode()
    otp    = generate_otp()
    expiry = otp_expiry()

    db = get_db()
    try:
        db.execute(
            """INSERT INTO users (name, email, phone, address, password, otp, otp_expiry)
               VALUES (?,?,?,?,?,?,?)""",
            (name, email, phone, address, hashed, otp, expiry)
        )
        db.commit()
        logger.info(f"New user registered: {email}")
        print(f"\n[OTP] Verification OTP for {email}: {otp}\n")
        session["pending_email"] = email
        return jsonify({
            "success": True,
            "message": f"Account created! Please verify your email.",
            "otp_demo": otp   # Remove in production
        })
    except Exception as e:
        db.rollback()
        if "UNIQUE constraint failed" in str(e):
            return jsonify({"success": False, "message": "Email already registered. Please login."}), 409
        logger.error(f"Register error: {e}")
        return jsonify({"success": False, "message": "Registration failed. Please try again."}), 500
    finally:
        db.close()


@app.route("/api/verify-otp", methods=["POST"])
def api_verify_otp():
    data  = request.get_json() or {}
    email = sanitize(data.get("email", "") or session.get("pending_email", ""))
    otp   = sanitize(data.get("otp", ""))

    db   = get_db()
    user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    db.close()
    if not user:
        return jsonify({"success": False, "message": "User not found"}), 404
    if user["otp"] != otp:
        return jsonify({"success": False, "message": "Invalid OTP. Please check and try again."}), 400
    if not is_otp_valid(user["otp_expiry"]):
        return jsonify({"success": False, "message": "OTP expired. Please request a new one."}), 400

    db = get_db()
    db.execute("UPDATE users SET is_verified=1, otp=NULL, otp_expiry=NULL WHERE email=?", (email,))
    # Create default notification preferences
    user_row = db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
    if user_row:
        db.execute(
            "INSERT OR IGNORE INTO notification_preferences (user_id) VALUES (?)",
            (user_row["id"],)
        )
    db.commit()
    db.close()
    session.pop("pending_email", None)
    return jsonify({"success": True, "message": "Email verified! You can now login."})


@app.route("/api/resend-otp", methods=["POST"])
@limiter.limit("5 per hour")
def api_resend_otp():
    data  = request.get_json() or {}
    email = sanitize(data.get("email", "") or session.get("pending_email", ""))
    if not email:
        return jsonify({"success": False, "message": "Email required"}), 400

    otp    = generate_otp()
    expiry = otp_expiry()
    db     = get_db()
    result = db.execute("UPDATE users SET otp=?, otp_expiry=? WHERE email=? AND is_verified=0",
                        (otp, expiry, email))
    db.commit()
    db.close()
    if result.rowcount == 0:
        return jsonify({"success": False, "message": "Email not found or already verified"}), 404
    print(f"\n[OTP] Resent OTP for {email}: {otp}\n")
    return jsonify({"success": True, "message": "New OTP sent.", "otp_demo": otp})


@app.route("/api/login", methods=["POST"])
@limiter.limit("10 per minute")
def api_login():
    data  = request.get_json() or {}
    email = sanitize(data.get("email", ""))
    pwd   = data.get("password", "")

    db   = get_db()
    user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    db.close()

    if not user or not bcrypt.checkpw(pwd.encode(), user["password"].encode()):
        return jsonify({"success": False, "message": "Invalid email or password"}), 401
    if not user["is_verified"]:
        session["pending_email"] = email
        return jsonify({
            "success": False,
            "message": "Please verify your email first.",
            "redirect": "/otp"
        }), 403

    session.permanent = data.get("remember", False)
    session["user_id"] = user["id"]
    session["name"]    = user["name"]
    session["email"]   = user["email"]
    session["role"]    = user["role"]
    logger.info(f"User login: {email}")
    return jsonify({
        "success": True,
        "message": f"Welcome back, {user['name']}!",
        "data": {"name": user["name"], "role": user["role"]}
    })


@app.route("/api/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"success": True, "message": "Logged out successfully"})


@app.route("/api/me")
def api_me():
    if "user_id" not in session:
        return jsonify({"success": False, "message": "Not logged in"}), 401
    return jsonify({"success": True, "data": {
        "id":    session["user_id"],
        "name":  session["name"],
        "email": session["email"],
        "role":  session["role"]
    }})


# ── Profile ───────────────────────────────────────────────────────────────────

@app.route("/api/profile", methods=["GET"])
@login_required
def api_get_profile():
    db   = get_db()
    user = db.execute(
        "SELECT id, name, email, phone, address, role, is_verified, created_at FROM users WHERE id=?",
        (session["user_id"],)
    ).fetchone()
    pref = db.execute(
        "SELECT * FROM notification_preferences WHERE user_id=?",
        (session["user_id"],)
    ).fetchone()
    db.close()
    if not user:
        return jsonify({"success": False, "message": "User not found"}), 404
    return jsonify({
        "success": True,
        "data": {**dict(user), "preferences": dict(pref) if pref else None}
    })


@app.route("/api/profile", methods=["PUT"])
@login_required
def api_update_profile():
    data    = request.get_json() or {}
    name    = sanitize(data.get("name", ""))
    phone   = sanitize(data.get("phone", ""))
    address = sanitize(data.get("address", ""))

    if not name:
        return jsonify({"success": False, "message": "Name is required"}), 400
    if phone and not validate_phone(phone):
        return jsonify({"success": False, "message": "Invalid mobile number"}), 400

    db = get_db()
    db.execute(
        "UPDATE users SET name=?, phone=?, address=?, updated_at=datetime('now') WHERE id=?",
        (name, phone, address, session["user_id"])
    )
    db.commit()
    db.close()
    session["name"] = name
    return jsonify({"success": True, "message": "Profile updated successfully!"})


@app.route("/api/profile/change-password", methods=["POST"])
@login_required
def api_change_password():
    data     = request.get_json() or {}
    current  = data.get("current_password", "")
    new_pwd  = data.get("new_password", "")
    confirm  = data.get("confirm_password", "")

    if new_pwd != confirm:
        return jsonify({"success": False, "message": "New passwords do not match"}), 400
    ok, msg = validate_password(new_pwd)
    if not ok:
        return jsonify({"success": False, "message": msg}), 400

    db   = get_db()
    user = db.execute("SELECT password FROM users WHERE id=?", (session["user_id"],)).fetchone()
    if not user or not bcrypt.checkpw(current.encode(), user["password"].encode()):
        db.close()
        return jsonify({"success": False, "message": "Current password is incorrect"}), 401

    hashed = bcrypt.hashpw(new_pwd.encode(), bcrypt.gensalt()).decode()
    db.execute("UPDATE users SET password=? WHERE id=?", (hashed, session["user_id"]))
    db.commit()
    db.close()
    return jsonify({"success": True, "message": "Password changed successfully!"})


@app.route("/api/profile/preferences", methods=["PUT"])
@login_required
def api_update_preferences():
    data = request.get_json() or {}
    db   = get_db()
    db.execute(
        """INSERT INTO notification_preferences (user_id, email_enabled, sms_enabled, maintenance_alerts, booking_updates, promotional)
           VALUES (?,?,?,?,?,?)
           ON CONFLICT(user_id) DO UPDATE SET
               email_enabled=excluded.email_enabled,
               sms_enabled=excluded.sms_enabled,
               maintenance_alerts=excluded.maintenance_alerts,
               booking_updates=excluded.booking_updates,
               promotional=excluded.promotional""",
        (
            session["user_id"],
            int(data.get("email_enabled", 1)),
            int(data.get("sms_enabled", 0)),
            int(data.get("maintenance_alerts", 1)),
            int(data.get("booking_updates", 1)),
            int(data.get("promotional", 0)),
        )
    )
    db.commit()
    db.close()
    return jsonify({"success": True, "message": "Preferences saved!"})


# ── Forgot Password ───────────────────────────────────────────────────────────

@app.route("/api/forgot-password", methods=["POST"])
@limiter.limit("5 per hour")
def api_forgot_password():
    data  = request.get_json() or {}
    email = sanitize(data.get("email", ""))
    db    = get_db()
    user  = db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
    if not user:
        db.close()
        # Return success to prevent email enumeration
        return jsonify({"success": True, "message": "If your email exists, an OTP has been sent."})

    otp    = generate_otp()
    expiry = otp_expiry(minutes=15)
    db.execute("UPDATE users SET otp=?, otp_expiry=? WHERE email=?", (otp, expiry, email))
    db.commit()
    db.close()
    print(f"\n[RESET OTP] Password reset OTP for {email}: {otp}\n")
    session["reset_email"] = email
    return jsonify({
        "success": True,
        "message": "OTP sent to your registered email. Valid for 15 minutes.",
        "otp_demo": otp   # Remove in production
    })


@app.route("/api/reset-password", methods=["POST"])
def api_reset_password():
    data   = request.get_json() or {}
    email  = sanitize(data.get("email", "") or session.get("reset_email", ""))
    otp    = sanitize(data.get("otp", ""))
    pwd    = data.get("password", "")
    confirm = data.get("confirm_password", "")

    if pwd != confirm:
        return jsonify({"success": False, "message": "Passwords do not match"}), 400
    ok, msg = validate_password(pwd)
    if not ok:
        return jsonify({"success": False, "message": msg}), 400

    db   = get_db()
    user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not user or user["otp"] != otp or not is_otp_valid(user["otp_expiry"]):
        db.close()
        return jsonify({"success": False, "message": "Invalid or expired OTP"}), 400

    hashed = bcrypt.hashpw(pwd.encode(), bcrypt.gensalt()).decode()
    db.execute("UPDATE users SET password=?, otp=NULL, otp_expiry=NULL WHERE email=?", (hashed, email))
    db.commit()
    db.close()
    session.pop("reset_email", None)
    return jsonify({"success": True, "message": "Password reset successfully! Please login."})


# ── Vehicles ──────────────────────────────────────────────────────────────────

@app.route("/api/vehicles", methods=["GET"])
@login_required
def api_get_vehicles():
    db   = get_db()
    rows = db.execute(
        "SELECT * FROM vehicles WHERE user_id=? AND is_active=1 ORDER BY created_at DESC",
        (session["user_id"],)
    ).fetchall()
    db.close()
    return jsonify({"success": True, "data": [dict(r) for r in rows]})


@app.route("/api/vehicles", methods=["POST"])
@login_required
def api_add_vehicle():
    data         = request.get_json() or {}
    brand        = sanitize(data.get("brand", ""))
    model        = sanitize(data.get("model", ""))
    year         = data.get("year")
    reg_number   = sanitize(data.get("reg_number", "")).upper()
    fuel_type    = sanitize(data.get("fuel_type", "petrol"))
    color        = sanitize(data.get("color", ""))
    odometer     = int(data.get("current_odometer", 0))
    purchase_date = sanitize(data.get("purchase_date", ""))
    last_svc_date = sanitize(data.get("last_service_date", ""))
    last_svc_km   = int(data.get("last_service_odometer", 0))

    if not brand or not model or not year or not reg_number:
        return jsonify({"success": False, "message": "Brand, model, year and registration are required"}), 400

    db = get_db()
    try:
        db.execute(
            """INSERT INTO vehicles (user_id, brand, model, year, reg_number, fuel_type, color,
               current_odometer, purchase_date, last_service_date, last_service_odometer)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (session["user_id"], brand, model, year, reg_number, fuel_type, color,
             odometer, purchase_date, last_svc_date, last_svc_km)
        )
        db.commit()
        vid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        logger.info(f"Vehicle {reg_number} added by user {session['user_id']}")
        save_notification(session["user_id"],
                          f"Vehicle {brand} {model} ({reg_number}) registered successfully!",
                          "vehicle")
        return jsonify({"success": True, "message": "Vehicle added successfully!", "data": {"id": vid}})
    except Exception as e:
        db.rollback()
        logger.error(f"Add vehicle error: {e}")
        return jsonify({"success": False, "message": "Failed to add vehicle"}), 500
    finally:
        db.close()


@app.route("/api/vehicles/<int:vid>", methods=["GET"])
@login_required
def api_get_vehicle(vid):
    db      = get_db()
    vehicle = db.execute(
        "SELECT * FROM vehicles WHERE id=? AND user_id=?",
        (vid, session["user_id"])
    ).fetchone()
    db.close()
    if not vehicle:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    return jsonify({"success": True, "data": dict(vehicle)})


@app.route("/api/vehicles/<int:vid>", methods=["PUT"])
@login_required
def api_update_vehicle(vid):
    data = request.get_json() or {}
    db   = get_db()
    v    = db.execute("SELECT id FROM vehicles WHERE id=? AND user_id=?",
                      (vid, session["user_id"])).fetchone()
    if not v:
        db.close()
        return jsonify({"success": False, "message": "Vehicle not found"}), 404

    db.execute(
        """UPDATE vehicles SET
           brand=?, model=?, year=?, reg_number=?, fuel_type=?, color=?,
           current_odometer=?, purchase_date=?, last_service_date=?,
           last_service_odometer=?, updated_at=datetime('now')
           WHERE id=? AND user_id=?""",
        (
            sanitize(data.get("brand", "")),
            sanitize(data.get("model", "")),
            data.get("year"),
            sanitize(data.get("reg_number", "")).upper(),
            sanitize(data.get("fuel_type", "petrol")),
            sanitize(data.get("color", "")),
            int(data.get("current_odometer", 0)),
            sanitize(data.get("purchase_date", "")),
            sanitize(data.get("last_service_date", "")),
            int(data.get("last_service_odometer", 0)),
            vid, session["user_id"]
        )
    )
    db.commit()
    db.close()
    return jsonify({"success": True, "message": "Vehicle updated successfully!"})


@app.route("/api/vehicles/<int:vid>", methods=["DELETE"])
@login_required
def api_delete_vehicle(vid):
    db = get_db()
    db.execute("UPDATE vehicles SET is_active=0 WHERE id=? AND user_id=?",
               (vid, session["user_id"]))
    db.commit()
    db.close()
    return jsonify({"success": True, "message": "Vehicle removed"})


# ── Maintenance ───────────────────────────────────────────────────────────────

@app.route("/api/vehicles/<int:vid>/health")
@login_required
def api_vehicle_health(vid):
    db = get_db()
    v  = db.execute("SELECT id FROM vehicles WHERE id=? AND user_id=?",
                    (vid, session["user_id"])).fetchone()
    db.close()
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    health = calculate_health_score(vid)
    return jsonify({"success": True, "data": health})


@app.route("/api/vehicles/<int:vid>/maintenance")
@login_required
def api_vehicle_maintenance(vid):
    db = get_db()
    v  = db.execute("SELECT id FROM vehicles WHERE id=? AND user_id=?",
                    (vid, session["user_id"])).fetchone()
    db.close()
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    predictions = compute_predictions(vid)
    health      = calculate_health_score(vid)
    history     = get_service_history(vid, limit=20)
    return jsonify({"success": True, "data": {
        "predictions": predictions,
        "health":      health,
        "history":     history,
    }})


@app.route("/api/vehicles/<int:vid>/maintenance", methods=["POST"])
@login_required
def api_log_maintenance(vid):
    data      = request.get_json() or {}
    component = sanitize(data.get("component", ""))
    svc_date  = sanitize(data.get("service_date", ""))
    odometer  = int(data.get("odometer_at_service", 0))
    cost      = float(data.get("cost", 0))
    notes     = sanitize(data.get("notes", ""))
    center_id = data.get("service_center_id")

    if not component or not svc_date:
        return jsonify({"success": False, "message": "Component and service date are required"}), 400

    db = get_db()
    v  = db.execute("SELECT * FROM vehicles WHERE id=? AND user_id=?",
                    (vid, session["user_id"])).fetchone()
    if not v:
        db.close()
        return jsonify({"success": False, "message": "Vehicle not found"}), 404

    try:
        db.execute(
            """INSERT INTO maintenance_records (vehicle_id, component, service_date, odometer_at_service, cost, notes, service_center_id)
               VALUES (?,?,?,?,?,?,?)""",
            (vid, component, svc_date, odometer, cost, notes, center_id)
        )
        # Update vehicle last service info if it's engine oil
        if component == "engine_oil":
            db.execute(
                "UPDATE vehicles SET last_service_date=?, last_service_odometer=? WHERE id=?",
                (svc_date, odometer, vid)
            )
        db.commit()
        return jsonify({"success": True, "message": "Maintenance record logged!"})
    except Exception as e:
        db.rollback()
        logger.error(f"Maintenance log error: {e}")
        return jsonify({"success": False, "message": "Failed to log maintenance"}), 500
    finally:
        db.close()


@app.route("/api/vehicles/<int:vid>/service-history")
@login_required
def api_service_history(vid):
    db = get_db()
    v  = db.execute("SELECT id FROM vehicles WHERE id=? AND user_id=?",
                    (vid, session["user_id"])).fetchone()
    db.close()
    if not v:
        return jsonify({"success": False, "message": "Vehicle not found"}), 404
    history = get_service_history(vid)
    return jsonify({"success": True, "data": history})


# ── Damage Detection ──────────────────────────────────────────────────────────

@app.route("/api/damage/analyze", methods=["POST"])
@login_required
def api_analyze_damage():
    if "image" not in request.files:
        return jsonify({"success": False, "message": "No image uploaded"}), 400

    f = request.files["image"]
    if not f or not allowed_file(f.filename):
        return jsonify({"success": False, "message": "Invalid file type. Use PNG, JPG, or WEBP"}), 400

    vehicle_id = request.form.get("vehicle_id")

    filename = secure_filename(f.filename)
    ts       = datetime.utcnow().strftime("%Y%m%d%H%M%S")
    filename = f"dmg_{session['user_id']}_{ts}_{filename}"
    path     = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    f.save(path)

    try:
        from damage_detection import analyze_damage, save_damage_report
        result    = analyze_damage(path, vehicle_id)
        report_id = save_damage_report(
            session["user_id"],
            vehicle_id if vehicle_id else None,
            f"static/uploads/{filename}",
            result
        )
        result["report_id"]  = report_id
        result["image_url"]  = f"/static/uploads/{filename}"
        return jsonify({"success": True, "data": result})
    except Exception as e:
        logger.error(f"Damage analysis error: {e}")
        return jsonify({"success": False, "message": "Analysis failed. Please try again."}), 500


@app.route("/api/damage/reports/my")
@login_required
def api_my_damage_reports():
    db   = get_db()
    rows = db.execute(
        """SELECT dr.*, v.brand, v.model, v.reg_number
           FROM damage_reports dr
           LEFT JOIN vehicles v ON dr.vehicle_id=v.id
           WHERE dr.user_id=? ORDER BY dr.created_at DESC""",
        (session["user_id"],)
    ).fetchall()
    db.close()
    reports = []
    for r in rows:
        d = dict(r)
        if d.get("analysis_result"):
            d["analysis_result"] = json.loads(d["analysis_result"])
        reports.append(d)
    return jsonify({"success": True, "data": reports})


@app.route("/api/damage/reports/<int:rid>/download")
@login_required
def api_download_damage_report(rid):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, HRFlowable
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm

    db     = get_db()
    report = db.execute(
        "SELECT dr.*, u.name, u.email FROM damage_reports dr JOIN users u ON dr.user_id=u.id WHERE dr.id=? AND dr.user_id=?",
        (rid, session["user_id"])
    ).fetchone()
    db.close()
    if not report:
        return jsonify({"success": False, "message": "Report not found"}), 404

    analysis = json.loads(report["analysis_result"]) if report["analysis_result"] else {}
    buf      = io.BytesIO()
    doc      = SimpleDocTemplate(buf, pagesize=A4, rightMargin=2*cm, leftMargin=2*cm,
                                 topMargin=2*cm, bottomMargin=2*cm)
    styles   = getSampleStyleSheet()
    story    = []

    story.append(Paragraph("<b>AutoCare Express</b>", styles["Title"]))
    story.append(Paragraph("Vehicle Damage Assessment Report", styles["Heading2"]))
    story.append(Paragraph(f"<i>⚠️ This is a preliminary AI-assisted assessment. Not a professional inspection report.</i>",
                            ParagraphStyle("disclaimer", parent=styles["Normal"], fontSize=8, textColor=colors.orange)))
    story.append(Spacer(1, 0.5*cm))
    story.append(Paragraph(f"<b>Report ID:</b> #{rid}", styles["Normal"]))
    story.append(Paragraph(f"<b>Generated:</b> {report['created_at']}", styles["Normal"]))
    story.append(Paragraph(f"<b>Customer:</b> {report['name']} ({report['email']})", styles["Normal"]))
    story.append(Paragraph(f"<b>Overall Severity:</b> {report['overall_severity']}", styles["Normal"]))
    story.append(Paragraph(f"<b>Estimated Repair Cost:</b> ₹{report['estimated_cost_min']:,.0f} – ₹{report['estimated_cost_max']:,.0f}", styles["Normal"]))
    story.append(Spacer(1, 0.5*cm))

    detections = analysis.get("detections", [])
    if detections:
        table_data = [["Damage Type", "Severity", "Location", "Confidence", "Estimated Cost"]]
        for d in detections:
            table_data.append([
                d.get("name", ""),
                d.get("severity", "").capitalize(),
                d.get("location", ""),
                f"{d.get('confidence_pct', 0)}%",
                f"₹{d.get('repair_cost_min', 0):,.0f}–₹{d.get('repair_cost_max', 0):,.0f}"
            ])
        tbl = Table(table_data, colWidths=[4.5*cm, 2.5*cm, 4*cm, 2.5*cm, 4*cm])
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B1220")),
            ("TEXTCOLOR",  (0, 0), (-1, 0), colors.white),
            ("FONTNAME",   (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE",   (0, 0), (-1, -1), 9),
            ("GRID",       (0, 0), (-1, -1), 0.3, colors.grey),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f0f4f8")]),
            ("TOPPADDING",    (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(tbl)

    story.append(Spacer(1, 1*cm))
    story.append(Paragraph(f"<b>Recommended Action:</b> {analysis.get('recommended_action', '')}", styles["Normal"]))
    story.append(Spacer(1, 0.5*cm))
    story.append(HRFlowable())
    story.append(Paragraph("<i>AutoCare Express – Your Intelligent Vehicle Service Partner</i>", styles["Normal"]))

    doc.build(story)
    buf.seek(0)
    return send_file(buf, mimetype="application/pdf",
                     download_name=f"damage_report_{rid}.pdf", as_attachment=True)


# ── Services ──────────────────────────────────────────────────────────────────

@app.route("/api/services")
def api_services():
    db   = get_db()
    rows = db.execute("SELECT * FROM services ORDER BY category, name").fetchall()
    db.close()
    return jsonify({"success": True, "data": [dict(r) for r in rows]})


# ── Service Centers ───────────────────────────────────────────────────────────

@app.route("/api/service-centers")
def api_service_centers():
    db   = get_db()
    rows = db.execute("SELECT * FROM service_centers WHERE is_active=1 ORDER BY city").fetchall()
    db.close()
    return jsonify({"success": True, "data": [dict(r) for r in rows]})


# ── Bookings ──────────────────────────────────────────────────────────────────

@app.route("/api/bookings", methods=["POST"])
@login_required
def api_create_booking():
    data       = request.get_json() or {}
    service_id = data.get("service_id")
    vehicle_id = data.get("vehicle_id")
    center_id  = data.get("service_center_id")
    vehicle_no = sanitize(data.get("vehicle_number", ""))
    mileage    = int(data.get("mileage", 0))
    notes      = sanitize(data.get("notes", ""))
    sched_date = sanitize(data.get("scheduled_date", ""))
    time_slot  = sanitize(data.get("time_slot", ""))

    if not service_id:
        return jsonify({"success": False, "message": "Please select a service"}), 400
    if not sched_date:
        return jsonify({"success": False, "message": "Please select a date"}), 400

    # If vehicle_id provided, get reg number from DB
    if vehicle_id:
        db2 = get_db()
        v   = db2.execute("SELECT reg_number, current_odometer FROM vehicles WHERE id=? AND user_id=?",
                          (vehicle_id, session["user_id"])).fetchone()
        db2.close()
        if v:
            vehicle_no = v["reg_number"]
            if not mileage:
                mileage = v["current_odometer"]

    code = generate_tracking_code()
    db   = get_db()
    try:
        db.execute(
            """INSERT INTO bookings (user_id, service_id, vehicle_id, service_center_id,
               tracking_code, vehicle_number, mileage, notes, scheduled_date, time_slot)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (session["user_id"], service_id, vehicle_id, center_id,
             code, vehicle_no, mileage, notes, sched_date, time_slot)
        )
        booking_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        db.execute(
            "INSERT INTO booking_status_history (booking_id, status, updated_by) VALUES (?,?,?)",
            (booking_id, "Pending", session["user_id"])
        )
        db.commit()
        logger.info(f"Booking {code} created by user {session['user_id']}")

        # Notification
        svc = db.execute("SELECT name FROM services WHERE id=?", (service_id,)).fetchone()
        svc_name = svc["name"] if svc else "Service"
        notify_user(
            session["user_id"],
            f"Booking confirmed! Tracking code: {code}. Service: {svc_name} on {sched_date}.",
            "booking",
            subject="AutoCare Express – Booking Confirmed"
        )

        return jsonify({
            "success": True,
            "message": "Booking created successfully!",
            "data": {"tracking_code": code, "booking_id": booking_id}
        })
    except Exception as e:
        db.rollback()
        logger.error(f"Booking error: {e}")
        return jsonify({"success": False, "message": "Booking failed. Please try again."}), 500
    finally:
        db.close()


@app.route("/api/bookings/my")
@login_required
def api_my_bookings():
    db   = get_db()
    rows = db.execute(
        """SELECT b.*, s.name as service_name, s.price, s.icon,
                  sc.name as center_name, sc.city
           FROM bookings b
           JOIN services s ON b.service_id=s.id
           LEFT JOIN service_centers sc ON b.service_center_id=sc.id
           WHERE b.user_id=? ORDER BY b.created_at DESC""",
        (session["user_id"],)
    ).fetchall()
    db.close()
    return jsonify({"success": True, "data": [dict(r) for r in rows]})


@app.route("/api/bookings/track/<code>")
def api_track(code):
    db      = get_db()
    booking = db.execute(
        """SELECT b.*, s.name as service_name, s.price, u.name as user_name,
                  sc.name as center_name, sc.address as center_address, sc.phone as center_phone
           FROM bookings b
           JOIN services s ON b.service_id=s.id
           JOIN users u ON b.user_id=u.id
           LEFT JOIN service_centers sc ON b.service_center_id=sc.id
           WHERE b.tracking_code=?""",
        (code,)
    ).fetchone()
    if not booking:
        db.close()
        return jsonify({"success": False, "message": "Tracking code not found"}), 404
    history = db.execute(
        "SELECT * FROM booking_status_history WHERE booking_id=? ORDER BY updated_at ASC",
        (booking["id"],)
    ).fetchall()
    db.close()
    return jsonify({"success": True, "data": {
        **dict(booking),
        "history": [dict(h) for h in history]
    }})


@app.route("/api/bookings/<int:bid>/cancel", methods=["POST"])
@login_required
def api_cancel_booking(bid):
    db      = get_db()
    booking = db.execute(
        "SELECT * FROM bookings WHERE id=? AND user_id=?",
        (bid, session["user_id"])
    ).fetchone()
    if not booking:
        db.close()
        return jsonify({"success": False, "message": "Booking not found"}), 404
    if booking["status"] in ("Completed", "Cancelled"):
        db.close()
        return jsonify({"success": False, "message": f"Cannot cancel a {booking['status']} booking"}), 400

    db.execute("UPDATE bookings SET status='Cancelled' WHERE id=?", (bid,))
    db.execute(
        "INSERT INTO booking_status_history (booking_id, status, updated_by) VALUES (?,?,?)",
        (bid, "Cancelled", session["user_id"])
    )
    db.commit()
    db.close()
    save_notification(session["user_id"],
                      f"Booking {booking['tracking_code']} has been cancelled.",
                      "booking")
    return jsonify({"success": True, "message": "Booking cancelled successfully"})


@app.route("/api/bookings/recommend")
@login_required
def api_recommend():
    mileage     = int(request.args.get("mileage", 0))
    suggestions = recommend_service(mileage)
    db          = get_db()
    services    = []
    for name in suggestions:
        row = db.execute("SELECT * FROM services WHERE name=?", (name,)).fetchone()
        if row:
            services.append(dict(row))
    db.close()
    return jsonify({"success": True, "data": services})


# ── Parts ─────────────────────────────────────────────────────────────────────

@app.route("/api/parts")
def api_parts():
    search   = sanitize(request.args.get("search", ""))
    category = sanitize(request.args.get("category", ""))
    brand    = sanitize(request.args.get("brand", ""))
    page     = int(request.args.get("page", 1))
    per_page = int(request.args.get("per_page", 9))
    offset   = (page - 1) * per_page

    db     = get_db()
    query  = "SELECT * FROM parts WHERE 1=1"
    params = []
    if search:
        query  += " AND (name LIKE ? OR description LIKE ? OR compatibility LIKE ?)"
        params += [f"%{search}%", f"%{search}%", f"%{search}%"]
    if category:
        query  += " AND category=?"
        params.append(category)
    if brand:
        query  += " AND brand=?"
        params.append(brand)

    total = db.execute(f"SELECT COUNT(*) FROM ({query})", params).fetchone()[0]
    query += " ORDER BY name LIMIT ? OFFSET ?"
    params += [per_page, offset]
    rows   = db.execute(query, params).fetchall()

    # Get distinct categories and brands
    categories = [r[0] for r in db.execute("SELECT DISTINCT category FROM parts ORDER BY category").fetchall()]
    brands     = [r[0] for r in db.execute("SELECT DISTINCT brand FROM parts WHERE brand IS NOT NULL ORDER BY brand").fetchall()]
    db.close()

    return jsonify({
        "success": True,
        "data": [dict(r) for r in rows],
        "total": total, "page": page, "per_page": per_page,
        "categories": categories, "brands": brands
    })


# ── Cart ──────────────────────────────────────────────────────────────────────

@app.route("/api/cart", methods=["GET"])
@login_required
def api_get_cart():
    db   = get_db()
    rows = db.execute(
        """SELECT c.id, c.quantity, p.id as part_id, p.name, p.price, p.image_path,
                  p.stock, p.brand, p.category
           FROM cart c JOIN parts p ON c.part_id=p.id
           WHERE c.user_id=?""",
        (session["user_id"],)
    ).fetchall()
    db.close()
    items = [dict(r) for r in rows]
    total = sum(i["price"] * i["quantity"] for i in items)
    count = sum(i["quantity"] for i in items)
    return jsonify({"success": True, "data": items, "total": total, "count": count})


@app.route("/api/cart", methods=["POST"])
@login_required
def api_add_cart():
    data    = request.get_json() or {}
    part_id = data.get("part_id")
    qty     = int(data.get("quantity", 1))

    db   = get_db()
    part = db.execute("SELECT * FROM parts WHERE id=?", (part_id,)).fetchone()
    if not part or part["stock"] < qty:
        db.close()
        return jsonify({"success": False, "message": "Insufficient stock or part not found"}), 400

    existing = db.execute("SELECT * FROM cart WHERE user_id=? AND part_id=?",
                          (session["user_id"], part_id)).fetchone()
    if existing:
        new_qty = existing["quantity"] + qty
        if new_qty > part["stock"]:
            db.close()
            return jsonify({"success": False, "message": "Cannot add more than available stock"}), 400
        db.execute("UPDATE cart SET quantity=? WHERE id=?", (new_qty, existing["id"]))
    else:
        db.execute("INSERT INTO cart (user_id, part_id, quantity) VALUES (?,?,?)",
                   (session["user_id"], part_id, qty))
    db.commit()
    db.close()
    return jsonify({"success": True, "message": f"{part['name']} added to cart!"})


@app.route("/api/cart/<int:cart_id>", methods=["PUT"])
@login_required
def api_update_cart(cart_id):
    data = request.get_json() or {}
    qty  = int(data.get("quantity", 1))
    db   = get_db()
    if qty <= 0:
        db.execute("DELETE FROM cart WHERE id=? AND user_id=?", (cart_id, session["user_id"]))
    else:
        db.execute("UPDATE cart SET quantity=? WHERE id=? AND user_id=?",
                   (qty, cart_id, session["user_id"]))
    db.commit()
    db.close()
    return jsonify({"success": True, "message": "Cart updated"})


@app.route("/api/cart/<int:cart_id>", methods=["DELETE"])
@login_required
def api_remove_cart(cart_id):
    db = get_db()
    db.execute("DELETE FROM cart WHERE id=? AND user_id=?", (cart_id, session["user_id"]))
    db.commit()
    db.close()
    return jsonify({"success": True, "message": "Item removed from cart"})


# ── Orders / Payment ──────────────────────────────────────────────────────────

@app.route("/api/orders", methods=["POST"])
@login_required
def api_create_order():
    data   = request.get_json() or {}
    method = sanitize(data.get("payment_method", "card"))
    db     = get_db()
    try:
        items = db.execute(
            """SELECT c.quantity, p.id as part_id, p.price, p.name, p.stock
               FROM cart c JOIN parts p ON c.part_id=p.id
               WHERE c.user_id=?""",
            (session["user_id"],)
        ).fetchall()
        if not items:
            db.close()
            return jsonify({"success": False, "message": "Your cart is empty"}), 400

        for item in items:
            if item["stock"] < item["quantity"]:
                db.close()
                return jsonify({"success": False,
                                "message": f"Insufficient stock for {item['name']}"}), 400

        total  = sum(i["price"] * i["quantity"] for i in items)
        txn_id = generate_transaction_id()

        db.execute(
            """INSERT INTO orders (user_id, total_amount, payment_method, payment_status, order_status, transaction_id)
               VALUES (?,?,?,'Paid','Processing',?)""",
            (session["user_id"], total, method, txn_id)
        )
        order_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]

        for item in items:
            db.execute(
                "INSERT INTO order_items (order_id, part_id, quantity, unit_price) VALUES (?,?,?,?)",
                (order_id, item["part_id"], item["quantity"], item["price"])
            )
            db.execute("UPDATE parts SET stock=stock-? WHERE id=?",
                       (item["quantity"], item["part_id"]))

        db.execute("DELETE FROM cart WHERE user_id=?", (session["user_id"],))
        db.commit()
        logger.info(f"Order {order_id} created, txn {txn_id}, ₹{total}")

        notify_user(
            session["user_id"],
            f"Order #{order_id} placed! Payment of ₹{total:,.0f} received. Transaction: {txn_id}",
            "payment",
            subject="AutoCare Express – Order Confirmed"
        )
        return jsonify({
            "success": True,
            "message": "Order placed successfully!",
            "data": {"order_id": order_id, "transaction_id": txn_id, "total": total}
        })
    except Exception as e:
        db.rollback()
        logger.error(f"Order error: {e}")
        return jsonify({"success": False, "message": "Order creation failed"}), 500
    finally:
        db.close()


@app.route("/api/orders/my")
@login_required
def api_my_orders():
    db     = get_db()
    orders = db.execute(
        "SELECT * FROM orders WHERE user_id=? ORDER BY created_at DESC",
        (session["user_id"],)
    ).fetchall()
    result = []
    for o in orders:
        items = db.execute(
            "SELECT oi.*, p.name, p.brand FROM order_items oi JOIN parts p ON oi.part_id=p.id WHERE oi.order_id=?",
            (o["id"],)
        ).fetchall()
        result.append({**dict(o), "items": [dict(i) for i in items]})
    db.close()
    return jsonify({"success": True, "data": result})


# ── Invoice PDF ───────────────────────────────────────────────────────────────

@app.route("/api/orders/<int:order_id>/invoice")
@login_required
def api_invoice(order_id):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, HRFlowable
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm

    db    = get_db()
    order = db.execute("SELECT * FROM orders WHERE id=? AND user_id=?",
                       (order_id, session["user_id"])).fetchone()
    if not order:
        db.close()
        return jsonify({"success": False, "message": "Order not found"}), 404
    items = db.execute(
        "SELECT oi.*, p.name, p.brand FROM order_items oi JOIN parts p ON oi.part_id=p.id WHERE oi.order_id=?",
        (order_id,)
    ).fetchall()
    user = db.execute("SELECT name, email, phone, address FROM users WHERE id=?",
                      (session["user_id"],)).fetchone()
    db.close()

    buf    = io.BytesIO()
    doc    = SimpleDocTemplate(buf, pagesize=A4, rightMargin=2*cm, leftMargin=2*cm,
                               topMargin=2*cm, bottomMargin=2*cm)
    styles = getSampleStyleSheet()
    story  = []

    story.append(Paragraph("<b>AutoCare Express</b>", styles["Title"]))
    story.append(Paragraph("Tax Invoice / Receipt", styles["Heading2"]))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#00C2FF")))
    story.append(Spacer(1, 0.5*cm))
    story.append(Paragraph(f"<b>Order #:</b> {order_id}", styles["Normal"]))
    story.append(Paragraph(f"<b>Transaction ID:</b> {order['transaction_id']}", styles["Normal"]))
    story.append(Paragraph(f"<b>Date:</b> {order['created_at']}", styles["Normal"]))
    story.append(Paragraph(f"<b>Customer:</b> {user['name']} ({user['email']})", styles["Normal"]))
    if user["phone"]:
        story.append(Paragraph(f"<b>Phone:</b> {user['phone']}", styles["Normal"]))
    story.append(Paragraph(f"<b>Payment Method:</b> {order['payment_method'].upper()}", styles["Normal"]))
    story.append(Paragraph(f"<b>Status:</b> {order['payment_status']}", styles["Normal"]))
    story.append(Spacer(1, 0.5*cm))

    table_data = [["#", "Item", "Brand", "Qty", "Unit Price", "Amount"]]
    for idx, item in enumerate(items, 1):
        table_data.append([
            str(idx),
            item["name"],
            item["brand"] or "-",
            str(item["quantity"]),
            f"₹{item['unit_price']:,.0f}",
            f"₹{item['unit_price'] * item['quantity']:,.0f}"
        ])
    table_data.append(["", "", "", "", "<b>TOTAL</b>", f"<b>₹{order['total_amount']:,.0f}</b>"])

    tbl = Table(table_data, colWidths=[1*cm, 6*cm, 3*cm, 1.5*cm, 2.5*cm, 3*cm])
    tbl.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0), colors.HexColor("#0B1220")),
        ("TEXTCOLOR",     (0, 0), (-1, 0), colors.white),
        ("FONTNAME",      (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",      (0, 0), (-1, -1), 9),
        ("GRID",          (0, 0), (-1, -1), 0.3, colors.grey),
        ("ROWBACKGROUNDS",(0, 1), (-1, -2), [colors.white, colors.HexColor("#f0f4f8")]),
        ("FONTNAME",      (0, -1), (-1, -1), "Helvetica-Bold"),
        ("BACKGROUND",    (0, -1), (-1, -1), colors.HexColor("#e0f7ff")),
        ("ALIGN",         (3, 0), (-1, -1), "CENTER"),
        ("TOPPADDING",    (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 1*cm))
    story.append(HRFlowable())
    story.append(Paragraph("<i>Thank you for choosing AutoCare Express! Drive safe.</i>", styles["Normal"]))
    story.append(Paragraph("support@autocare.in | +91-1800-000-0000", styles["Normal"]))

    doc.build(story)
    buf.seek(0)
    return send_file(buf, mimetype="application/pdf",
                     download_name=f"invoice_{order_id}.pdf", as_attachment=True)


# ── Reviews ───────────────────────────────────────────────────────────────────

@app.route("/api/reviews", methods=["GET"])
def api_get_reviews():
    db   = get_db()
    rows = db.execute(
        """SELECT r.*, u.name as user_name FROM reviews r
           JOIN users u ON r.user_id=u.id
           ORDER BY r.created_at DESC LIMIT 50"""
    ).fetchall()
    avg  = db.execute("SELECT ROUND(AVG(rating),1) FROM reviews").fetchone()[0] or 0
    db.close()
    return jsonify({"success": True, "data": [dict(r) for r in rows], "avg_rating": avg})


@app.route("/api/reviews", methods=["POST"])
@login_required
def api_post_review():
    data       = request.get_json() or {}
    rating     = int(data.get("rating", 0))
    comment    = sanitize(data.get("comment", ""))
    booking_id = data.get("booking_id")

    if rating < 1 or rating > 5:
        return jsonify({"success": False, "message": "Rating must be between 1 and 5"}), 400
    if not comment:
        return jsonify({"success": False, "message": "Please write a review comment"}), 400

    db = get_db()
    db.execute(
        "INSERT INTO reviews (user_id, booking_id, rating, comment) VALUES (?,?,?,?)",
        (session["user_id"], booking_id, rating, comment)
    )
    db.commit()
    db.close()
    return jsonify({"success": True, "message": "Thank you for your review!"})


# ── Notifications ─────────────────────────────────────────────────────────────

@app.route("/api/notifications")
@login_required
def api_notifications():
    db   = get_db()
    rows = db.execute(
        "SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 30",
        (session["user_id"],)
    ).fetchall()
    unread = db.execute(
        "SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0",
        (session["user_id"],)
    ).fetchone()[0]
    db.close()
    return jsonify({"success": True, "data": [dict(r) for r in rows], "unread_count": unread})


@app.route("/api/notifications/read", methods=["POST"])
@login_required
def api_mark_notifications_read():
    db = get_db()
    db.execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (session["user_id"],))
    db.commit()
    db.close()
    return jsonify({"success": True})


# ── Chatbot ───────────────────────────────────────────────────────────────────

@app.route("/api/chatbot", methods=["POST"])
def api_chatbot():
    data    = request.get_json() or {}
    message = sanitize(data.get("message", ""))
    if not message:
        return jsonify({"success": False, "message": "Empty message"}), 400
    reply = chatbot_reply(message)
    db    = get_db()
    db.execute("INSERT INTO chatbot_logs (user_id, message, response) VALUES (?,?,?)",
               (session.get("user_id"), message, reply))
    db.commit()
    db.close()
    return jsonify({"success": True, "data": {"reply": reply}})


# ── Dashboard summary ─────────────────────────────────────────────────────────

@app.route("/api/dashboard")
@login_required
def api_dashboard():
    db = get_db()
    uid = session["user_id"]
    vehicles     = db.execute("SELECT COUNT(*) FROM vehicles WHERE user_id=? AND is_active=1", (uid,)).fetchone()[0]
    bookings     = db.execute("SELECT COUNT(*) FROM bookings WHERE user_id=?", (uid,)).fetchone()[0]
    orders       = db.execute("SELECT COUNT(*) FROM orders WHERE user_id=?", (uid,)).fetchone()[0]
    notifications = db.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0", (uid,)).fetchone()[0]
    recent_bookings = db.execute(
        """SELECT b.tracking_code, b.status, b.scheduled_date, s.name as service_name
           FROM bookings b JOIN services s ON b.service_id=s.id
           WHERE b.user_id=? ORDER BY b.created_at DESC LIMIT 3""", (uid,)
    ).fetchall()
    recent_vehicles = db.execute(
        "SELECT id, brand, model, year, reg_number FROM vehicles WHERE user_id=? AND is_active=1 LIMIT 3",
        (uid,)
    ).fetchall()
    db.close()

    # Quick health scores for each vehicle
    vehicle_health = []
    for v in recent_vehicles:
        h = calculate_health_score(v["id"])
        vehicle_health.append({
            "id":    v["id"],
            "name":  f"{v['brand']} {v['model']} ({v['year']})",
            "reg":   v["reg_number"],
            "score": h["score"] if h else 0,
            "label": h["label"] if h else "Unknown",
            "color": h["color"] if h else "#64748B",
        })

    return jsonify({"success": True, "data": {
        "vehicles_count":    vehicles,
        "bookings_count":    bookings,
        "orders_count":      orders,
        "unread_notifications": notifications,
        "recent_bookings":   [dict(r) for r in recent_bookings],
        "vehicle_health":    vehicle_health,
    }})


# ── Admin APIs ────────────────────────────────────────────────────────────────

@app.route("/api/admin/bookings")
@admin_required
def api_admin_bookings():
    page     = int(request.args.get("page", 1))
    per_page = 15
    offset   = (page - 1) * per_page
    search   = sanitize(request.args.get("search", ""))
    status   = sanitize(request.args.get("status", ""))
    db       = get_db()
    query    = """SELECT b.*, s.name as service_name, u.name as user_name, u.email,
                         sc.name as center_name
                  FROM bookings b JOIN services s ON b.service_id=s.id
                  JOIN users u ON b.user_id=u.id
                  LEFT JOIN service_centers sc ON b.service_center_id=sc.id
                  WHERE 1=1"""
    params   = []
    if search:
        query  += " AND (b.tracking_code LIKE ? OR u.name LIKE ? OR b.vehicle_number LIKE ?)"
        params += [f"%{search}%", f"%{search}%", f"%{search}%"]
    if status:
        query  += " AND b.status=?"
        params.append(status)
    total  = db.execute(f"SELECT COUNT(*) FROM ({query})", params).fetchone()[0]
    query += " ORDER BY b.created_at DESC LIMIT ? OFFSET ?"
    params += [per_page, offset]
    rows   = db.execute(query, params).fetchall()
    db.close()
    return jsonify({"success": True, "data": [dict(r) for r in rows], "total": total})


@app.route("/api/admin/bookings/<int:bid>/status", methods=["PUT"])
@admin_required
def api_admin_update_status(bid):
    data   = request.get_json() or {}
    status = sanitize(data.get("status", ""))
    notes  = sanitize(data.get("notes", ""))
    valid  = ["Pending", "Confirmed", "Vehicle Received", "In Progress",
              "Quality Check", "Completed", "Cancelled"]
    if status not in valid:
        return jsonify({"success": False, "message": "Invalid status"}), 400
    db      = get_db()
    booking = db.execute("SELECT user_id, tracking_code FROM bookings WHERE id=?", (bid,)).fetchone()
    if not booking:
        db.close()
        return jsonify({"success": False, "message": "Booking not found"}), 404
    db.execute("UPDATE bookings SET status=?, updated_at=datetime('now') WHERE id=?", (status, bid))
    db.execute(
        "INSERT INTO booking_status_history (booking_id, status, notes, updated_by) VALUES (?,?,?,?)",
        (bid, status, notes, session["user_id"])
    )
    db.commit()
    db.close()
    notify_user(
        booking["user_id"],
        f"Your booking {booking['tracking_code']} status updated to: {status}. {notes}",
        "status",
        subject=f"AutoCare Express – Booking Status: {status}"
    )
    logger.info(f"Admin updated booking {bid} to {status}")
    return jsonify({"success": True, "message": "Status updated"})


@app.route("/api/admin/parts", methods=["GET"])
@admin_required
def api_admin_parts():
    db   = get_db()
    rows = db.execute("SELECT * FROM parts ORDER BY name").fetchall()
    db.close()
    return jsonify({"success": True, "data": [dict(r) for r in rows]})


@app.route("/api/admin/parts", methods=["POST"])
@admin_required
def api_admin_add_part():
    data    = request.get_json() or {}
    name    = sanitize(data.get("name", ""))
    desc    = sanitize(data.get("description", ""))
    brand   = sanitize(data.get("brand", ""))
    price   = float(data.get("price", 0))
    stock   = int(data.get("stock", 0))
    cat     = sanitize(data.get("category", "general"))
    compat  = sanitize(data.get("compatibility", ""))
    img     = sanitize(data.get("image_path", ""))
    if not name or price <= 0:
        return jsonify({"success": False, "message": "Name and price required"}), 400
    db = get_db()
    db.execute(
        "INSERT INTO parts (name, description, brand, price, stock, category, compatibility, image_path) VALUES (?,?,?,?,?,?,?,?)",
        (name, desc, brand, price, stock, cat, compat, img)
    )
    db.commit()
    db.close()
    return jsonify({"success": True, "message": "Part added"})


@app.route("/api/admin/parts/<int:pid>", methods=["PUT"])
@admin_required
def api_admin_update_part(pid):
    data = request.get_json() or {}
    db   = get_db()
    db.execute(
        """UPDATE parts SET name=?, description=?, brand=?, price=?, stock=?, category=?, compatibility=?, image_path=?
           WHERE id=?""",
        (
            sanitize(data.get("name", "")),
            sanitize(data.get("description", "")),
            sanitize(data.get("brand", "")),
            float(data.get("price", 0)),
            int(data.get("stock", 0)),
            sanitize(data.get("category", "general")),
            sanitize(data.get("compatibility", "")),
            sanitize(data.get("image_path", "")),
            pid
        )
    )
    db.commit()
    db.close()
    return jsonify({"success": True, "message": "Part updated"})


@app.route("/api/admin/parts/<int:pid>", methods=["DELETE"])
@admin_required
def api_admin_delete_part(pid):
    db = get_db()
    db.execute("DELETE FROM parts WHERE id=?", (pid,))
    db.commit()
    db.close()
    return jsonify({"success": True, "message": "Part deleted"})


@app.route("/api/admin/orders")
@admin_required
def api_admin_orders():
    db   = get_db()
    rows = db.execute(
        "SELECT o.*, u.name as user_name, u.email FROM orders o JOIN users u ON o.user_id=u.id ORDER BY o.created_at DESC"
    ).fetchall()
    db.close()
    return jsonify({"success": True, "data": [dict(r) for r in rows]})


@app.route("/api/admin/orders/<int:oid>/status", methods=["PUT"])
@admin_required
def api_admin_order_status(oid):
    data   = request.get_json() or {}
    status = sanitize(data.get("order_status", ""))
    db     = get_db()
    db.execute("UPDATE orders SET order_status=? WHERE id=?", (status, oid))
    db.commit()
    db.close()
    return jsonify({"success": True, "message": "Order status updated"})


@app.route("/api/admin/users")
@admin_required
def api_admin_users():
    db   = get_db()
    rows = db.execute(
        "SELECT id, name, email, phone, role, is_verified, created_at FROM users ORDER BY created_at DESC"
    ).fetchall()
    db.close()
    return jsonify({"success": True, "data": [dict(r) for r in rows]})


@app.route("/api/admin/vehicles")
@admin_required
def api_admin_vehicles():
    db   = get_db()
    rows = db.execute(
        """SELECT v.*, u.name as user_name, u.email
           FROM vehicles v JOIN users u ON v.user_id=u.id
           WHERE v.is_active=1 ORDER BY v.created_at DESC"""
    ).fetchall()
    db.close()
    return jsonify({"success": True, "data": [dict(r) for r in rows]})


@app.route("/api/admin/maintenance-alerts")
@admin_required
def api_admin_maintenance_alerts():
    alerts = get_all_maintenance_alerts()
    return jsonify({"success": True, "data": alerts, "count": len(alerts)})


@app.route("/api/admin/damage-reports")
@admin_required
def api_admin_damage_reports():
    db   = get_db()
    rows = db.execute(
        """SELECT dr.*, u.name as user_name, u.email
           FROM damage_reports dr JOIN users u ON dr.user_id=u.id
           ORDER BY dr.created_at DESC"""
    ).fetchall()
    db.close()
    reports = []
    for r in rows:
        d = dict(r)
        d.pop("analysis_result", None)  # Don't send full JSON in list view
        reports.append(d)
    return jsonify({"success": True, "data": reports})


@app.route("/api/admin/reviews")
@admin_required
def api_admin_reviews():
    db   = get_db()
    rows = db.execute(
        "SELECT r.*, u.name as user_name FROM reviews r JOIN users u ON r.user_id=u.id ORDER BY r.created_at DESC"
    ).fetchall()
    db.close()
    return jsonify({"success": True, "data": [dict(r) for r in rows]})


@app.route("/api/admin/reviews/<int:rid>", methods=["DELETE"])
@admin_required
def api_admin_delete_review(rid):
    db = get_db()
    db.execute("DELETE FROM reviews WHERE id=?", (rid,))
    db.commit()
    db.close()
    return jsonify({"success": True, "message": "Review deleted"})


@app.route("/api/admin/maintenance-rules")
@admin_required
def api_admin_maintenance_rules():
    db   = get_db()
    rows = db.execute("SELECT * FROM maintenance_rules ORDER BY component").fetchall()
    db.close()
    return jsonify({"success": True, "data": [dict(r) for r in rows]})


@app.route("/api/admin/maintenance-rules/<int:rid>", methods=["PUT"])
@admin_required
def api_admin_update_rule(rid):
    data = request.get_json() or {}
    db   = get_db()
    db.execute(
        """UPDATE maintenance_rules SET interval_km=?, interval_days=?,
           estimated_cost_min=?, estimated_cost_max=? WHERE id=?""",
        (data.get("interval_km"), data.get("interval_days"),
         data.get("estimated_cost_min", 0), data.get("estimated_cost_max", 0), rid)
    )
    db.commit()
    db.close()
    return jsonify({"success": True, "message": "Rule updated"})


@app.route("/api/admin/notifications/check", methods=["POST"])
@admin_required
def api_admin_trigger_notifications():
    count = check_and_send_maintenance_alerts()
    return jsonify({"success": True, "message": f"Maintenance alert check complete. {count} alerts sent."})


# ── Analytics ─────────────────────────────────────────────────────────────────

@app.route("/api/admin/analytics")
@admin_required
def api_analytics():
    db = get_db()
    total_bookings  = db.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
    total_revenue   = db.execute("SELECT COALESCE(SUM(total_amount),0) FROM orders WHERE payment_status='Paid'").fetchone()[0]
    total_users     = db.execute("SELECT COUNT(*) FROM users WHERE role='user'").fetchone()[0]
    total_orders    = db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    total_vehicles  = db.execute("SELECT COUNT(*) FROM vehicles WHERE is_active=1").fetchone()[0]
    total_damage    = db.execute("SELECT COUNT(*) FROM damage_reports").fetchone()[0]
    pending_bk      = db.execute("SELECT COUNT(*) FROM bookings WHERE status='Pending'").fetchone()[0]
    low_stock_parts = db.execute("SELECT COUNT(*) FROM parts WHERE stock < 10").fetchone()[0]

    status_dist  = db.execute("SELECT status, COUNT(*) as count FROM bookings GROUP BY status").fetchall()
    popular_svc  = db.execute(
        """SELECT s.name, COUNT(*) as count FROM bookings b
           JOIN services s ON b.service_id=s.id GROUP BY b.service_id
           ORDER BY count DESC LIMIT 6"""
    ).fetchall()
    daily_trend  = db.execute(
        "SELECT DATE(created_at) as day, COUNT(*) as bookings FROM bookings GROUP BY day ORDER BY day DESC LIMIT 7"
    ).fetchall()
    daily_rev    = db.execute(
        """SELECT DATE(created_at) as day, SUM(total_amount) as revenue
           FROM orders WHERE payment_status='Paid' GROUP BY day ORDER BY day DESC LIMIT 7"""
    ).fetchall()
    avg_rating   = db.execute("SELECT ROUND(AVG(rating),1) FROM reviews").fetchone()[0] or 0
    maint_alerts = get_all_maintenance_alerts()
    db.close()

    return jsonify({"success": True, "data": {
        "total_bookings":     total_bookings,
        "total_revenue":      total_revenue,
        "total_users":        total_users,
        "total_orders":       total_orders,
        "total_vehicles":     total_vehicles,
        "total_damage_reports": total_damage,
        "pending_bookings":   pending_bk,
        "low_stock_parts":    low_stock_parts,
        "avg_rating":         avg_rating,
        "maintenance_alert_count": len(maint_alerts),
        "status_distribution": [dict(r) for r in status_dist],
        "popular_services":    [dict(r) for r in popular_svc],
        "daily_bookings":      [dict(r) for r in daily_trend],
        "daily_revenue":       [dict(r) for r in daily_rev],
    }})


# ── File Upload (admin) ───────────────────────────────────────────────────────

@app.route("/api/upload", methods=["POST"])
@admin_required
def api_upload():
    if "file" not in request.files:
        return jsonify({"success": False, "message": "No file"}), 400
    f = request.files["file"]
    if not f or not allowed_file(f.filename):
        return jsonify({"success": False, "message": "Invalid file type"}), 400
    filename = secure_filename(f.filename)
    path     = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    f.save(path)
    return jsonify({"success": True, "data": {"path": f"static/uploads/{filename}"}})


# ── Export CSV ────────────────────────────────────────────────────────────────

@app.route("/api/admin/export/<string:entity>")
@admin_required
def api_export(entity):
    db      = get_db()
    mapping = {
        "bookings": """SELECT b.id, b.tracking_code, u.name, u.email, s.name as service,
                              b.status, b.vehicle_number, b.scheduled_date, b.created_at
                       FROM bookings b JOIN users u ON b.user_id=u.id JOIN services s ON b.service_id=s.id""",
        "orders":   """SELECT o.id, u.name, u.email, o.total_amount, o.payment_method,
                              o.payment_status, o.order_status, o.transaction_id, o.created_at
                       FROM orders o JOIN users u ON o.user_id=u.id""",
        "users":    "SELECT id, name, email, phone, role, is_verified, created_at FROM users",
        "vehicles": """SELECT v.id, v.brand, v.model, v.year, v.reg_number, v.fuel_type,
                              v.current_odometer, u.name as owner, u.email, v.created_at
                       FROM vehicles v JOIN users u ON v.user_id=u.id WHERE v.is_active=1""",
    }
    query = mapping.get(entity)
    if not query:
        db.close()
        return jsonify({"success": False, "message": "Invalid entity"}), 400

    rows   = db.execute(query).fetchall()
    db.close()
    buf    = io.StringIO()
    writer = csv.writer(buf)
    if rows:
        writer.writerow(rows[0].keys())
        writer.writerows([list(r) for r in rows])
    buf.seek(0)
    return send_file(io.BytesIO(buf.getvalue().encode()),
                     mimetype="text/csv",
                     download_name=f"{entity}.csv",
                     as_attachment=True)


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    init_db()

    # Optional: Start background scheduler
    try:
        if app.config.get("SCHEDULER_ENABLED", True) and not app.debug:
            from apscheduler.schedulers.background import BackgroundScheduler
            scheduler = BackgroundScheduler()
            scheduler.add_job(
                check_and_send_maintenance_alerts,
                "interval",
                hours=24,
                id="maintenance_check"
            )
            scheduler.start()
            logger.info("Background maintenance scheduler started")
    except Exception as e:
        logger.warning(f"Scheduler not started: {e}")

    app.run(debug=app.config["DEBUG"], host="0.0.0.0", port=5000)
