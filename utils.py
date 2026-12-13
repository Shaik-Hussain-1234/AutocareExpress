import re
import random
import string
import uuid
import secrets
from datetime import datetime, timedelta
from functools import wraps
from flask import session, jsonify, redirect, url_for, request


# ── Auth decorators ──────────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "Login required", "redirect": "/login"}), 401
            return redirect(url_for("login_page"))
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session or session.get("role") != "admin":
            return jsonify({"success": False, "message": "Admin access required"}), 403
        return f(*args, **kwargs)
    return decorated


# ── Generators ───────────────────────────────────────────────────────────────

def generate_otp():
    return str(random.randint(100000, 999999))


def otp_expiry(minutes=10):
    return (datetime.utcnow() + timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S")


def is_otp_valid(expiry_str):
    if not expiry_str:
        return False
    try:
        expiry = datetime.strptime(expiry_str, "%Y-%m-%d %H:%M:%S")
        return datetime.utcnow() < expiry
    except ValueError:
        return False


def generate_tracking_code():
    prefix = "AC"
    suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=8))
    return f"{prefix}{suffix}"


def generate_transaction_id():
    return f"TXN{uuid.uuid4().hex[:12].upper()}"


def generate_reset_token():
    return secrets.token_urlsafe(32)


# ── Validation ───────────────────────────────────────────────────────────────

def validate_email(email):
    return bool(re.match(r"^[\w\.\+\-]+@[\w\-]+\.[a-zA-Z]{2,}$", email.strip()))


def validate_phone(phone):
    """Validate 10-digit Indian mobile number (may optionally start with +91 or 0)."""
    digits = re.sub(r"[\s\-\+\(\)]", "", phone)
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    if digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    return bool(re.match(r"^[6-9]\d{9}$", digits))


def validate_password(password):
    """Min 8 chars, 1 uppercase, 1 digit, 1 special char."""
    if len(password) < 8:
        return False, "Password must be at least 8 characters"
    if not re.search(r"[A-Z]", password):
        return False, "Password must contain at least one uppercase letter"
    if not re.search(r"\d", password):
        return False, "Password must contain at least one number"
    return True, "OK"


def sanitize(value):
    if not isinstance(value, str):
        return value
    return value.strip()


def format_inr(amount):
    return f"₹{amount:,.0f}"


# ── Smart recommendation ──────────────────────────────────────────────────────

def recommend_service(mileage):
    suggestions = []
    if mileage >= 5000:
        suggestions.append("Oil Change")
    if mileage >= 10000:
        suggestions.append("Tyre Rotation")
    if mileage >= 20000:
        suggestions.extend(["Brake Inspection", "Engine Tune-up"])
    if mileage >= 40000:
        suggestions.append("Full Service")
    if not suggestions:
        suggestions.append("General Inspection")
    return suggestions


# ── Chatbot ───────────────────────────────────────────────────────────────────

CHATBOT_RESPONSES = {
    "book":       "You can book a service on the Booking page. Select your vehicle, choose a service, pick a date and time slot!",
    "track":      "Go to the Tracking page and enter your booking code (e.g., ACXXXXXXXX) to see real-time status updates.",
    "service":    "We offer Oil Change, Brake Inspection, Engine Tune-up, AC Service, Battery Replacement, Tyre Rotation, Denting & Painting, and more!",
    "price":      "Services start from ₹499. Oil Change ₹799, Engine Tune-up ₹2,499, Full Service ₹4,999. All prices in Indian Rupees.",
    "hours":      "Our service centers are open Monday–Saturday 8 AM to 8 PM, and Sunday 9 AM to 5 PM.",
    "payment":    "We accept Card and UPI payments. All transactions are secured and processed instantly.",
    "part":       "Visit our Parts Marketplace to browse 15+ genuine spare parts. Filter by category, brand, or search by name.",
    "vehicle":    "Register your vehicles in the Vehicles section. We'll track maintenance schedules and send timely reminders.",
    "maintenance":"Our AI maintenance engine monitors 12 critical components including engine oil, brake pads, tyres, battery, and more!",
    "damage":     "Use our AI Damage Analyzer to upload vehicle photos and get a preliminary damage assessment with repair cost estimates.",
    "cancel":     "To cancel a booking, go to your Dashboard > My Bookings and click Cancel. Cancellations must be made before the service date.",
    "review":     "You can leave a review on the Reviews page after your service is completed. We love your feedback!",
    "admin":      "Admin login is at /login. Use admin@autocare.com with the configured admin password.",
    "help":       "I can help with booking, tracking, services, pricing, parts, vehicles, maintenance, damage analysis, payment, and reviews. Just ask!",
    "hello":      "Hello! Welcome to AutoCare Express 🚗 I'm AutoBot, your AI assistant. How can I help you today?",
    "hi":         "Hi there! Welcome to AutoCare Express 🚗 I'm here to help with all your vehicle service needs!",
    "otp":        "If you didn't receive your OTP, please check your email or click 'Resend OTP' on the verification page. OTPs expire after 10 minutes.",
    "password":   "To reset your password, go to Login > Forgot Password and enter your registered email address.",
    "emergency":  "For emergency roadside assistance, book the 'Emergency Roadside' service and our team will reach you within 30 minutes!",
}

DEFAULT_RESPONSE = (
    "I didn't quite understand that. I can help with: "
    "booking services, tracking bookings, spare parts, vehicle maintenance, "
    "damage detection, pricing, or account help. Type 'help' for a full list!"
)


def chatbot_reply(message: str) -> str:
    msg = message.lower().strip()
    for keyword, response in CHATBOT_RESPONSES.items():
        if keyword in msg:
            return response
    return DEFAULT_RESPONSE
