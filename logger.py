import logging
import os
from logging.handlers import RotatingFileHandler

def setup_logger(app):
    os.makedirs("logs", exist_ok=True)

    formatter = logging.Formatter(
        "[%(asctime)s] %(levelname)s in %(module)s: %(message)s"
    )

    # File handler
    file_handler = RotatingFileHandler(
        "logs/autocare.log", maxBytes=1_000_000, backupCount=5
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.INFO)

    # Error handler
    error_handler = RotatingFileHandler(
        "logs/errors.log", maxBytes=500_000, backupCount=3
    )
    error_handler.setFormatter(formatter)
    error_handler.setLevel(logging.ERROR)

    app.logger.addHandler(file_handler)
    app.logger.addHandler(error_handler)
    app.logger.setLevel(logging.INFO)

    return app.logger
