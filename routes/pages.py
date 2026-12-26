from flask import Blueprint, jsonify, redirect, render_template, send_from_directory, session, url_for
from auth_utils import login_required, role_required

pages_bp = Blueprint("pages", __name__)


@pages_bp.route("/")
def index():
    return render_template("index.html")


@pages_bp.route("/register")
def register_page():
    return render_template("register.html")


@pages_bp.route("/login")
def login_page():
    return render_template("login.html")


@pages_bp.route("/otp")
def otp_page():
    return render_template("otp.html")


@pages_bp.route("/forgot-password")
def forgot_page():
    return render_template("forgot.html")


@pages_bp.route("/reset-password")
def reset_password_page():
    return render_template("reset_password.html")


@pages_bp.route("/shop/<int:seller_id>")
def shop_storefront_page(seller_id):
    return render_template("shop_storefront.html", seller_id=seller_id)


@pages_bp.route("/product/<int:pid>")
def product_detail_page(pid):
    return render_template("product_detail.html", product_id=pid)


@pages_bp.route("/dashboard")
@login_required
def dashboard_redirect():
    role = session.get("role")
    if role == "mechanic":
        return redirect(url_for("pages.mechanic_dashboard"))
    if role == "seller":
        return redirect(url_for("pages.seller_dashboard"))
    return render_template("dashboard_customer.html")


@pages_bp.route("/mechanic/dashboard")
@role_required("mechanic")
def mechanic_dashboard():
    return render_template("dashboard_mechanic.html")


@pages_bp.route("/seller/dashboard")
@role_required("seller")
def seller_dashboard():
    return render_template("dashboard_seller.html")


@pages_bp.route("/garage")
@pages_bp.route("/vehicles")
@login_required
def garage_page():
    return render_template("garage.html")


@pages_bp.route("/vehicles/<int:vid>")
@pages_bp.route("/vehicles/<int:vid>/maintenance")
@login_required
def vehicle_profile_page(vid):
    return render_template("vehicle_profile.html", vehicle_id=vid)


@pages_bp.route("/booking")
def booking_page():
    return render_template("booking.html")


@pages_bp.route("/diagnostics")
@pages_bp.route("/damage-analyzer")
@login_required
def diagnostics_page():
    return render_template("diagnostics.html")


@pages_bp.route("/parts")
def parts_page():
    return render_template("parts.html")


@pages_bp.route("/cart")
def cart_page():
    return render_template("cart.html")


@pages_bp.route("/payment")
@login_required
def payment_page():
    return render_template("payment.html")


@pages_bp.route("/tracking")
def tracking_page():
    return render_template("tracking.html")


@pages_bp.route("/orders")
@login_required
def orders_page():
    return render_template("orders.html")


@pages_bp.route("/nearby-mechanics")
@pages_bp.route("/service-centers")
def nearby_mechanics_page():
    return render_template("nearby_mechanics.html")


@pages_bp.route("/roadside")
def roadside_page():
    return render_template("roadside.html")


@pages_bp.route("/reviews")
def reviews_page():
    return render_template("reviews.html")


@pages_bp.route("/account")
@pages_bp.route("/profile")
@login_required
def account_page():
    return render_template("account.html")


@pages_bp.route("/health")
def health_check():
    from extensions import db
    from sqlalchemy import text
    try:
        db.session.execute(text("SELECT id FROM users LIMIT 1"))
        db.session.execute(text("SELECT id FROM reward_transactions LIMIT 1"))
        from flask import current_app
        return jsonify({"status":"healthy","database":"connected","build":current_app.config["BUILD_ID"]})
    except Exception as exc:
        db.session.rollback()
        from flask import current_app
        current_app.logger.exception("Database health check failed")
        return jsonify({"status": "unhealthy", "database": "unavailable"}), 503


@pages_bp.route("/manifest.json")
def pwa_manifest():
    return send_from_directory("static", "manifest.json", mimetype="application/manifest+json")


@pages_bp.route("/sw.js")
def pwa_sw():
    return send_from_directory("static", "sw.js", mimetype="application/javascript")
