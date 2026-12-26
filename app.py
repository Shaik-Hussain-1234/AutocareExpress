"""
app.py – AutoCare Express Application Factory & Entrypoint.
"""

import os
from flask import Flask, jsonify, render_template, request
from decimal import InvalidOperation
from sqlalchemy.exc import IntegrityError
from flask_wtf.csrf import CSRFError
from flask_wtf.csrf import generate_csrf

from config import config
from extensions import csrf, db, limiter, migrate
from logger import setup_logger


def create_app(config_name: str = None) -> Flask:
    if not config_name:
        config_name = os.getenv("FLASK_ENV", "development")

    app = Flask(__name__)
    app.config.from_object(config.get(config_name, config["default"]))
    if config_name == "production":
        if not os.getenv("SECRET_KEY"):
            raise RuntimeError("Set a strong, stable SECRET_KEY before deploying production.")
        if not os.getenv("DATABASE_URL"):
            raise RuntimeError("Set DATABASE_URL to a persistent database before deploying production.")
        if app.config["PAYMENT_MODE"] not in ("test","live"):
            raise RuntimeError("PAYMENT_MODE must be test or live.")

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["PRIVATE_STORAGE_DIR"], exist_ok=True)
    setup_logger(app)

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    limiter.init_app(app)

    from routes.pages import pages_bp
    from routes.auth import auth_bp
    from routes.garage import garage_bp
    from routes.bookings import bookings_bp
    from routes.mechanic import mechanic_bp
    from routes.towing import towing_bp
    from routes.marketplace import marketplace_bp
    from routes.seller import seller_bp
    from routes.orders import orders_bp
    from routes.payments import payments_bp
    from routes.ai import ai_bp
    from routes.social import social_bp
    from routes.maintenance_cli import maintenance_cli

    for bp in (
        pages_bp, auth_bp, garage_bp, bookings_bp, mechanic_bp,
        towing_bp, marketplace_bp, seller_bp, orders_bp,
        payments_bp, ai_bp, social_bp,
    ):
        app.register_blueprint(bp)

    app.cli.add_command(maintenance_cli)

    @app.context_processor
    def inject_globals():
        return {"csrf_token": generate_csrf}

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-AutoCare-Build",app.config["BUILD_ID"])
        if app.config.get("LOCAL_DEMO_MODE") and response.mimetype=="text/html":response.headers["Cache-Control"]="no-store"
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.path.startswith("/api/") and request.cookies: response.headers.setdefault("Cache-Control","private, no-store")
        if not app.config.get("DEBUG") and app.config.get("SESSION_COOKIE_SECURE"):response.headers.setdefault("Strict-Transport-Security","max-age=31536000")
        return response

    @app.errorhandler(CSRFError)
    def csrf_error(err):
        return jsonify(success=False,message="Session expired; refresh the page and try again."),400
    @app.errorhandler(ValueError)
    @app.errorhandler(TypeError)
    @app.errorhandler(InvalidOperation)
    def invalid_input(err):
        db.session.rollback()
        app.logger.warning("Invalid input: %s",type(err).__name__)
        return jsonify(success=False,message="Invalid or incomplete input."),400
    @app.errorhandler(IntegrityError)
    def conflict(err):
        db.session.rollback()
        return jsonify(success=False,message="Conflicting record. Refresh and try again."),409

    @app.errorhandler(404)
    def not_found(err):
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "message": "Resource not found"}), 404
        return render_template("404.html"), 404

    @app.errorhandler(403)
    def forbidden(err):
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "message": "Access denied"}), 403
        return render_template("404.html"), 403

    @app.errorhandler(500)
    def server_error(err):
        app.logger.error(f"Unhandled server error: {err}")
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "message": "Internal server error"}), 500
        return render_template("500.html"), 500

    if not app.config.get("TESTING"):
        with app.app_context():
            try:
                db.create_all()
                from scripts.seed_and_migrate import ensure_schema_columns, seed_reference_catalogs
                ensure_schema_columns()
                seed_reference_catalogs()
            except Exception as exc:
                db.session.rollback()
                app.logger.exception("Database startup initialization failed")
                if config_name == "production":
                    raise RuntimeError("Database initialization failed; check database connection, schema and permissions.") from exc
                app.logger.warning("Development database initialization failed; check /health.")

    return app


app = create_app()

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        from scripts.seed_and_migrate import ensure_schema_columns, seed_demo_data, seed_reference_catalogs
        ensure_schema_columns()
        seed_reference_catalogs()
        if app.config.get("LOCAL_DEMO_MODE"):seed_demo_data()
    if app.config.get("SCHEDULER_ENABLED"):
        from apscheduler.schedulers.background import BackgroundScheduler
        from services.notification_service import run_scheduled_expiry_and_maintenance_reminders
        def scheduled():
            with app.app_context():run_scheduled_expiry_and_maintenance_reminders()
        scheduler=BackgroundScheduler()
        scheduler.add_job(scheduled,"interval",hours=24,id="maintenance-reminders",max_instances=1)
        scheduler.start()
    app.run(debug=False, host=os.getenv("HOST","127.0.0.1"), port=int(os.getenv("PORT", 5000)),use_reloader=False)
