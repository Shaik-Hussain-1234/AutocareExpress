"""
app.py – AutoCare Express Application Factory & Entrypoint.
"""

import os
from flask import Flask, jsonify, render_template, request
from flask_wtf.csrf import generate_csrf

from config import config
from extensions import csrf, db, limiter, migrate
from logger import setup_logger


def create_app(config_name: str = None) -> Flask:
    if not config_name:
        config_name = os.getenv("FLASK_ENV", "development")

    app = Flask(__name__)
    app.config.from_object(config.get(config_name, config["default"]))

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
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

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
                app.logger.warning(f"Startup DB init skipped: {exc}")

    return app


app = create_app()

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        from scripts.seed_and_migrate import ensure_schema_columns, seed_demo_data, seed_reference_catalogs
        ensure_schema_columns()
        seed_reference_catalogs()
        seed_demo_data()
    app.run(debug=app.config["DEBUG"], host="0.0.0.0", port=int(os.getenv("PORT", 5000)))
