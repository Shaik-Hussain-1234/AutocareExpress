"""
models.py – Normalized SQLAlchemy Relational Schema for AutoCare Express.
Supports PostgreSQL (production) and SQLite (local development).
Strictly 3 user roles: customer, mechanic, seller (zero admin role).
"""

import json
from datetime import datetime, timezone
from decimal import Decimal
from extensions import db
from sqlalchemy import false


def utcnow():
    return datetime.now(timezone.utc)


SERVICE_STAGES = [
    "Booking submitted",
    "Booking confirmed",
    "Mechanic assigned",
    "Vehicle pickup scheduled",
    "Vehicle collected",
    "Vehicle received at garage",
    "Initial inspection started",
    "Inspection completed",
    "Repair quotation generated",
    "Awaiting customer approval",
    "Repair approved",
    "Spare parts arranged",
    "Repair in progress",
    "Repair completed",
    "Quality inspection",
    "Final billing",
    "Ready for pickup or delivery",
    "Vehicle delivered",
    "Service completed",
]

TOWING_STAGES = [
    "Request submitted",
    "Awaiting acceptance",
    "Towing request accepted",
    "Tow vehicle dispatched",
    "Tow vehicle approaching",
    "Arrived at pickup location",
    "Vehicle collected",
    "Vehicle in transit to garage",
    "Vehicle delivered to garage",
    "Towing completed",
    "Inspection started",
    "Cancelled or unavailable",
]

SHIPMENT_STAGES = [
    "Order placed",
    "Payment confirmed",
    "Seller confirmed",
    "Order processing",
    "Product packed",
    "Shipment created",
    "Courier collected",
    "Shipped",
    "In transit",
    "Arrived at sorting facility",
    "Arrived at destination facility",
    "Out for delivery",
    "Delivered",
]


class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(160), unique=True, nullable=False, index=True)
    phone = db.Column(db.String(20), nullable=True)
    address = db.Column(db.Text, nullable=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="customer", index=True)
    profile_photo = db.Column(db.String(255), nullable=True)
    is_verified = db.Column(db.Boolean, default=False, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    otp_code = db.Column(db.String(12), nullable=True)
    otp_expires_at = db.Column(db.DateTime, nullable=True)
    otp_attempts = db.Column(db.Integer, default=0, nullable=False)
    email_verify_token = db.Column(db.String(120), nullable=True)
    loyalty_points = db.Column(db.Integer, default=0, nullable=False)
    deletion_requested = db.Column(db.Boolean, default=False, nullable=False)
    deletion_reason = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "phone": self.phone,
            "address": self.address,
            "role": self.role,
            "profile_photo": self.profile_photo,
            "is_verified": self.is_verified,
            "is_active": self.is_active,
            "loyalty_points": self.loyalty_points,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class PasswordResetToken(db.Model):
    __tablename__ = "password_reset_tokens"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token = db.Column(db.String(128), unique=True, nullable=False, index=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    used = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class CustomerProfile(db.Model):
    __tablename__ = "customer_profiles"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    emergency_contact_name = db.Column(db.String(120), nullable=True)
    emergency_contact_phone = db.Column(db.String(20), nullable=True)
    preferred_language = db.Column(db.String(10), default="en", nullable=False)


class MechanicProfile(db.Model):
    __tablename__ = "mechanic_profiles"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    business_reg_number = db.Column(db.String(80), nullable=True)
    gst_number = db.Column(db.String(30), nullable=True)
    years_experience = db.Column(db.Integer, default=1, nullable=False)
    specializations_json = db.Column(db.Text, default="[]")
    verification_status = db.Column(db.String(30), default="pending", nullable=False)
    razorpay_account_id = db.Column(db.String(80), nullable=True)
    kyc_status = db.Column(db.String(30), default="not_started")
    settlement_status = db.Column(db.String(30), default="unconnected")


class SellerProfile(db.Model):
    __tablename__ = "seller_profiles"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    store_name = db.Column(db.String(160), nullable=False)
    store_description = db.Column(db.Text, nullable=True)
    store_address = db.Column(db.Text, nullable=True)
    city = db.Column(db.String(80), nullable=True)
    state = db.Column(db.String(80), nullable=True)
    pincode = db.Column(db.String(15), nullable=True)
    business_phone = db.Column(db.String(20), nullable=True)
    business_email = db.Column(db.String(160), nullable=True)
    gst_number = db.Column(db.String(30), nullable=True)
    verification_status = db.Column(db.String(30), default="pending", nullable=False)
    lat = db.Column(db.Float, nullable=True)
    lng = db.Column(db.Float, nullable=True)
    opening_time = db.Column(db.String(20), default="09:00 AM")
    closing_time = db.Column(db.String(20), default="08:30 PM")
    delivery_available = db.Column(db.Boolean, default=True)
    pickup_available = db.Column(db.Boolean, default=True)
    cover_image = db.Column(db.String(255), nullable=True)
    logo_image = db.Column(db.String(255), nullable=True)
    product_categories_json = db.Column(db.Text, default="[]")
    razorpay_account_id = db.Column(db.String(80), nullable=True)
    kyc_status = db.Column(db.String(30), default="not_started")
    settlement_status = db.Column(db.String(30), default="unconnected")
    is_demo = db.Column(db.Boolean, default=False)


class Garage(db.Model):
    __tablename__ = "garages"
    id = db.Column(db.Integer, primary_key=True)
    mechanic_profile_id = db.Column(db.Integer, db.ForeignKey("mechanic_profiles.id", ondelete="CASCADE"), nullable=True, index=True)
    owner_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    name = db.Column(db.String(160), nullable=False)
    address = db.Column(db.Text, nullable=False)
    city = db.Column(db.String(80), nullable=True, index=True)
    state = db.Column(db.String(80), nullable=True)
    pincode = db.Column(db.String(15), nullable=True)
    phone = db.Column(db.String(25), nullable=True)
    email = db.Column(db.String(160), nullable=True)
    lat = db.Column(db.Float, nullable=True)
    lng = db.Column(db.Float, nullable=True)
    opening_time = db.Column(db.String(20), default="09:00 AM")
    closing_time = db.Column(db.String(20), default="08:00 PM")
    offers_towing = db.Column(db.Boolean, default=False, nullable=False)
    towing_base_charge = db.Column(db.Numeric(10, 2), default=Decimal("500.00"))
    towing_per_km_charge = db.Column(db.Numeric(10, 2), default=Decimal("35.00"))
    coverage_radius_km = db.Column(db.Integer, default=25)
    specializations_json = db.Column(db.Text, default="[]")
    photos_json = db.Column(db.Text, default="[]")
    rating_avg = db.Column(db.Float, default=0)
    review_count = db.Column(db.Integer, default=0)
    is_available = db.Column(db.Boolean, default=True, nullable=False)
    is_verified = db.Column(db.Boolean, default=False, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    is_demo = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self):
        specs = []
        try:
            specs = json.loads(self.specializations_json or "[]")
        except Exception:
            specs = []
        return {
            "id": self.id,
            "owner_user_id": self.owner_user_id,
            "name": self.name,
            "address": self.address,
            "city": self.city,
            "state": self.state,
            "pincode": self.pincode,
            "phone": self.phone,
            "email": self.email,
            "lat": self.lat,
            "lng": self.lng,
            "opening_time": self.opening_time,
            "closing_time": self.closing_time,
            "offers_towing": self.offers_towing,
            "towing_base_charge": float(self.towing_base_charge or 500),
            "towing_per_km_charge": float(self.towing_per_km_charge or 35),
            "specializations": ", ".join(specs) if isinstance(specs, list) else str(specs),
            "specializations_list": specs,
            "rating_avg": float(self.rating_avg or 0) if self.review_count else 0,
            "review_count": self.review_count,
            "is_available": self.is_available,
            "is_verified": self.is_verified,
            "is_demo": self.is_demo,
        }


class Address(db.Model):
    __tablename__ = "addresses"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    label = db.Column(db.String(50), default="Home")
    recipient_name = db.Column(db.String(120), nullable=True)
    phone = db.Column(db.String(20), nullable=True)
    line1 = db.Column(db.String(255), nullable=False)
    line2 = db.Column(db.String(255), nullable=True)
    city = db.Column(db.String(80), nullable=False)
    state = db.Column(db.String(80), nullable=False)
    pincode = db.Column(db.String(15), nullable=False)
    is_default = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=utcnow)

    def to_dict(self):
        return {
            "id": self.id, "label": self.label, "recipient_name": self.recipient_name,
            "phone": self.phone, "line1": self.line1, "line2": self.line2,
            "city": self.city, "state": self.state, "pincode": self.pincode, "is_default": self.is_default,
        }


class VehicleSpecification(db.Model):
    __tablename__ = "vehicle_specifications"
    id = db.Column(db.Integer, primary_key=True)
    brand = db.Column(db.String(80), nullable=False)
    model = db.Column(db.String(80), nullable=False)
    variant = db.Column(db.String(80), nullable=True)
    fuel_type = db.Column(db.String(30), nullable=False)
    transmission_type = db.Column(db.String(30), nullable=False)
    engine_cc = db.Column(db.Integer, nullable=True)
    battery_kwh = db.Column(db.Float, nullable=True)
    year_from = db.Column(db.Integer, default=2015)
    year_to = db.Column(db.Integer, default=2026)
    is_ev = db.Column(db.Boolean, default=False)
    service_interval_km = db.Column(db.Integer, default=10000)
    service_interval_days = db.Column(db.Integer, default=365)


class Vehicle(db.Model):
    __tablename__ = "vehicles"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_name = db.Column(db.String(120), nullable=False)
    owner_phone = db.Column(db.String(25), nullable=True)
    owner_email = db.Column(db.String(160), nullable=True)
    billing_address = db.Column(db.Text, nullable=True)
    reg_number = db.Column(db.String(30), nullable=False, index=True)
    brand = db.Column(db.String(80), nullable=False)
    model = db.Column(db.String(80), nullable=False)
    variant = db.Column(db.String(80), nullable=True)
    mfg_year = db.Column(db.Integer, nullable=False)
    reg_year = db.Column(db.Integer, nullable=True)
    color = db.Column(db.String(50), nullable=True)
    fuel_type = db.Column(db.String(30), default="petrol")
    transmission_type = db.Column(db.String(30), default="manual")
    engine_cc = db.Column(db.Integer, nullable=True)
    current_odometer = db.Column(db.Integer, default=0)
    driving_frequency = db.Column(db.String(30), default="moderate")
    photo_path = db.Column(db.String(255), nullable=True)
    purchase_date = db.Column(db.String(20), nullable=True)
    last_service_date = db.Column(db.String(20), nullable=True)
    last_service_odometer = db.Column(db.Integer, default=0)
    next_scheduled_service_date = db.Column(db.String(20), nullable=True)
    next_scheduled_service_km = db.Column(db.Integer, nullable=True)
    insurance_provider = db.Column(db.String(120), nullable=True)
    insurance_policy_no = db.Column(db.String(80), nullable=True)
    insurance_expiry = db.Column(db.String(20), nullable=True)
    puc_number = db.Column(db.String(80), nullable=True)
    puc_expiry = db.Column(db.String(20), nullable=True)
    warranty_info = db.Column(db.String(255), nullable=True)
    warranty_expiry = db.Column(db.String(20), nullable=True)
    preferred_garage_id = db.Column(db.Integer, db.ForeignKey("garages.id", ondelete="SET NULL"), nullable=True)
    is_primary = db.Column(db.Boolean, default=False, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    preferred_garage = db.relationship("Garage", lazy="joined")

    def to_dict(self):
        return {
            "id": self.id, "user_id": self.user_id, "owner_name": self.owner_name,
            "owner_phone": self.owner_phone, "owner_email": self.owner_email,
            "billing_address": self.billing_address, "reg_number": self.reg_number,
            "brand": self.brand, "model": self.model, "variant": self.variant,
            "mfg_year": self.mfg_year, "reg_year": self.reg_year, "color": self.color,
            "fuel_type": self.fuel_type, "transmission_type": self.transmission_type,
            "engine_cc": self.engine_cc, "current_odometer": self.current_odometer,
            "driving_frequency": self.driving_frequency, "photo_path": self.photo_path,
            "purchase_date": self.purchase_date, "last_service_date": self.last_service_date,
            "last_service_odometer": self.last_service_odometer,
            "next_scheduled_service_date": self.next_scheduled_service_date,
            "next_scheduled_service_km": self.next_scheduled_service_km,
            "insurance_provider": self.insurance_provider, "insurance_policy_no": self.insurance_policy_no,
            "insurance_expiry": self.insurance_expiry, "puc_number": self.puc_number,
            "puc_expiry": self.puc_expiry, "warranty_info": self.warranty_info,
            "warranty_expiry": self.warranty_expiry, "preferred_garage_id": self.preferred_garage_id,
            "is_primary": self.is_primary,
        }


class VehicleDocument(db.Model):
    __tablename__ = "vehicle_documents"
    id = db.Column(db.Integer, primary_key=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    doc_type = db.Column(db.String(40), nullable=False)
    title = db.Column(db.String(160), nullable=False)
    storage_key = db.Column(db.String(255), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(100), nullable=True)
    file_size = db.Column(db.Integer, default=0)
    expiry_date = db.Column(db.String(20), nullable=True)
    shared_with_garage_id = db.Column(db.Integer, db.ForeignKey("garages.id", ondelete="SET NULL"), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self):
        return {
            "id": self.id, "vehicle_id": self.vehicle_id, "doc_type": self.doc_type,
            "title": self.title, "original_filename": self.original_filename,
            "mime_type": self.mime_type, "file_size": self.file_size,
            "expiry_date": self.expiry_date, "shared_with_garage_id": self.shared_with_garage_id,
            "notes": self.notes, "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class MaintenanceRule(db.Model):
    __tablename__ = "maintenance_rules"
    id = db.Column(db.Integer, primary_key=True)
    component = db.Column(db.String(50), unique=True, nullable=False)
    display_name = db.Column(db.String(100), nullable=False)
    interval_km = db.Column(db.Integer, nullable=True)
    interval_days = db.Column(db.Integer, nullable=True)
    description = db.Column(db.Text, nullable=True)
    icon = db.Column(db.String(50), default="fa-wrench")
    estimated_cost_min = db.Column(db.Numeric(10, 2), default=Decimal("500.00"))
    estimated_cost_max = db.Column(db.Numeric(10, 2), default=Decimal("2000.00"))
    recommended_service_slug = db.Column(db.String(80), nullable=True)


class MaintenanceRecord(db.Model):
    __tablename__ = "maintenance_records"
    id = db.Column(db.Integer, primary_key=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False, index=True)
    component = db.Column(db.String(50), nullable=False)
    service_type = db.Column(db.String(120), nullable=True)
    service_date = db.Column(db.String(20), nullable=False)
    odometer_at_service = db.Column(db.Integer, default=0)
    cost = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    parts_replaced = db.Column(db.Text, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    recorded_by_garage_id = db.Column(db.Integer, db.ForeignKey("garages.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self):
        return {
            "id": self.id, "vehicle_id": self.vehicle_id, "component": self.component,
            "service_type": self.service_type or self.component, "service_date": self.service_date,
            "odometer_km": self.odometer_at_service, "odometer_at_service": self.odometer_at_service,
            "cost": float(self.cost or 0), "parts_replaced": self.parts_replaced, "notes": self.notes,
        }


class VehicleInspection(db.Model):
    __tablename__ = "vehicle_inspections"
    id = db.Column(db.Integer, primary_key=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False)
    booking_id = db.Column(db.Integer, db.ForeignKey("service_bookings.id", ondelete="SET NULL"), nullable=True)
    garage_id = db.Column(db.Integer, db.ForeignKey("garages.id", ondelete="SET NULL"), nullable=True)
    inspector_name = db.Column(db.String(120), nullable=True)
    odometer_reading = db.Column(db.Integer, default=0)
    summary = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)


class ComponentHealthRecord(db.Model):
    __tablename__ = "component_health_records"
    id = db.Column(db.Integer, primary_key=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False, index=True)
    component = db.Column(db.String(50), nullable=False)
    status = db.Column(db.String(20), default="grey")
    condition_note = db.Column(db.String(255), nullable=True)
    last_inspection_date = db.Column(db.String(20), nullable=True)
    last_replacement_date = db.Column(db.String(20), nullable=True)
    assessment_source = db.Column(db.String(80), default="Mechanic Inspection")
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)


class MaintenancePrediction(db.Model):
    __tablename__ = "maintenance_predictions"
    id = db.Column(db.Integer, primary_key=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False, index=True)
    component = db.Column(db.String(50), nullable=False)
    urgency = db.Column(db.String(30), nullable=False)
    predicted_due_km = db.Column(db.Integer, nullable=True)
    predicted_due_date = db.Column(db.String(20), nullable=True)
    estimated_cost = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    explanation = db.Column(db.Text, nullable=True)
    model_version = db.Column(db.String(60), default="rf-v1")
    created_at = db.Column(db.DateTime, default=utcnow)


class DamageDetectionReport(db.Model):
    __tablename__ = "damage_detection_reports"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True)
    original_image_path = db.Column(db.String(255), nullable=False)
    annotated_image_path = db.Column(db.String(255), nullable=False)
    model_version = db.Column(db.String(80), nullable=False)
    is_confident = db.Column(db.Boolean, default=False)
    detections_json = db.Column(db.Text, default="[]")
    overall_severity = db.Column(db.String(30), default="Uncertain")
    estimated_cost_min = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    estimated_cost_max = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    recommended_garage_id = db.Column(db.Integer, db.ForeignKey("garages.id", ondelete="SET NULL"), nullable=True)
    disclaimer = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self):
        dets = []
        try:
            dets = json.loads(self.detections_json or "[]")
        except Exception:
            dets = []
        return {
            "id": self.id, "user_id": self.user_id, "vehicle_id": self.vehicle_id,
            "original_image_path": self.original_image_path,
            "annotated_image_path": self.annotated_image_path,
            "model_version": self.model_version, "is_confident": self.is_confident,
            "detections": dets, "overall_severity": self.overall_severity,
            "summary": f"{self.overall_severity} ({len(dets)} detections)",
            "estimated_cost_min": float(self.estimated_cost_min or 0),
            "estimated_cost_max": float(self.estimated_cost_max or 0),
            "recommended_garage_id": self.recommended_garage_id,
            "disclaimer": self.disclaimer,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ServiceCatalog(db.Model):
    __tablename__ = "services"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    slug = db.Column(db.String(120), unique=True, nullable=False)
    category = db.Column(db.String(60), nullable=False)
    description = db.Column(db.Text, nullable=True)
    base_price = db.Column(db.Numeric(10, 2), nullable=False)
    duration_mins = db.Column(db.Integer, default=60)
    tax_rate = db.Column(db.Numeric(5, 2), default=Decimal("18.00"))
    icon = db.Column(db.String(50), default="fa-wrench")
    is_package = db.Column(db.Boolean, default=False)
    inclusions_json = db.Column(db.Text, default="[]")
    exclusions_json = db.Column(db.Text, default="[]")
    warranty_info = db.Column(db.String(120), nullable=True)
    is_active = db.Column(db.Boolean, default=True)

    def to_dict(self):
        try:
            inc = json.loads(self.inclusions_json or "[]")
        except Exception:
            inc = []
        try:
            exc = json.loads(self.exclusions_json or "[]")
        except Exception:
            exc = []
        return {
            "id": self.id, "name": self.name, "slug": self.slug, "category": self.category,
            "description": self.description, "base_price": float(self.base_price),
            "duration_mins": self.duration_mins, "estimated_duration": f"{self.duration_mins} mins",
            "tax_rate": float(self.tax_rate), "icon": self.icon,
            "is_package": bool(self.is_package), "inclusions": inc, "exclusions": exc,
            "warranty_info": self.warranty_info or "1 month / 1,000 km service warranty",
        }


class GarageServicePrice(db.Model):
    __tablename__ = "garage_service_prices"
    id = db.Column(db.Integer, primary_key=True)
    garage_id = db.Column(db.Integer, db.ForeignKey("garages.id", ondelete="CASCADE"), nullable=False)
    service_id = db.Column(db.Integer, db.ForeignKey("services.id", ondelete="CASCADE"), nullable=False)
    custom_price = db.Column(db.Numeric(10, 2), nullable=False)
    is_offered = db.Column(db.Boolean, default=True, nullable=False)
    __table_args__ = (db.UniqueConstraint("garage_id", "service_id", name="uq_garage_service"),)


class AppointmentSlot(db.Model):
    __tablename__ = "appointment_slots"
    id = db.Column(db.Integer, primary_key=True)
    garage_id = db.Column(db.Integer, db.ForeignKey("garages.id", ondelete="CASCADE"), nullable=False, index=True)
    slot_date = db.Column(db.String(20), nullable=False)
    slot_time = db.Column(db.String(20), nullable=False)
    max_capacity = db.Column(db.Integer, default=3, nullable=False)
    booked_count = db.Column(db.Integer, default=0, nullable=False)
    __table_args__ = (db.UniqueConstraint("garage_id", "slot_date", "slot_time", name="uq_garage_slot"),)


class ServiceBooking(db.Model):
    __tablename__ = "service_bookings"
    id = db.Column(db.Integer, primary_key=True)
    booking_code = db.Column(db.String(40), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True)
    vehicle_number = db.Column(db.String(30), nullable=False)
    odometer = db.Column(db.Integer, default=0)
    garage_id = db.Column(db.Integer, db.ForeignKey("garages.id", ondelete="SET NULL"), nullable=True, index=True)
    assigned_technician = db.Column(db.String(120), nullable=True)
    scheduled_date = db.Column(db.String(20), nullable=False)
    time_slot = db.Column(db.String(20), default="09:00 AM")
    service_mode = db.Column(db.String(30), default="garage_visit")
    pickup_address = db.Column(db.Text, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    photos_json = db.Column(db.Text, default="[]")
    status = db.Column(db.String(60), default="Booking submitted", nullable=False)
    estimated_amount = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    final_amount = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    payment_status = db.Column(db.String(30), default="Unpaid")
    estimated_completion = db.Column(db.String(60), nullable=True)
    towing_request_id = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    garage = db.relationship("Garage", lazy="joined")
    customer = db.relationship("User", lazy="joined")
    items = db.relationship("ServiceBookingItem", backref="booking", cascade="all, delete-orphan")
    status_history = db.relationship("ServiceStatusHistory", backref="booking", order_by="ServiceStatusHistory.id", cascade="all, delete-orphan")
    quotations = db.relationship("RepairQuotation", backref="booking", cascade="all, delete-orphan")
    job_card = db.relationship("JobCard", backref="booking", uselist=False, cascade="all, delete-orphan")


class ServiceBookingItem(db.Model):
    __tablename__ = "service_booking_items"
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("service_bookings.id", ondelete="CASCADE"), nullable=False)
    service_id = db.Column(db.Integer, db.ForeignKey("services.id", ondelete="SET NULL"), nullable=True)
    service_name = db.Column(db.String(120), nullable=False)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    tax_rate = db.Column(db.Numeric(5, 2), default=Decimal("18.00"))


class ServiceStatusHistory(db.Model):
    __tablename__ = "service_status_history"
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("service_bookings.id", ondelete="CASCADE"), nullable=False)
    status = db.Column(db.String(60), nullable=False)
    notes = db.Column(db.Text, nullable=True)
    updated_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class JobCard(db.Model):
    __tablename__ = "job_cards"
    id = db.Column(db.Integer, primary_key=True)
    job_card_number = db.Column(db.String(40), unique=True, nullable=False)
    booking_id = db.Column(db.Integer, db.ForeignKey("service_bookings.id", ondelete="CASCADE"), unique=True, nullable=False)
    odometer_reading = db.Column(db.Integer, default=0)
    initial_condition = db.Column(db.Text, nullable=True)
    checklist_json = db.Column(db.Text, default="{}")
    identified_issues = db.Column(db.Text, nullable=True)
    recommended_repairs = db.Column(db.Text, nullable=True)
    mechanic_notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)


class RepairQuotation(db.Model):
    __tablename__ = "repair_quotations"
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("service_bookings.id", ondelete="CASCADE"), nullable=False)
    version = db.Column(db.Integer, default=1)
    subtotal = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    tax_amount = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    total_amount = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    status = db.Column(db.String(30), default="pending")
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    items = db.relationship("QuotationItem", backref="quotation", cascade="all, delete-orphan")


class QuotationItem(db.Model):
    __tablename__ = "quotation_items"
    id = db.Column(db.Integer, primary_key=True)
    quotation_id = db.Column(db.Integer, db.ForeignKey("repair_quotations.id", ondelete="CASCADE"), nullable=False)
    item_type = db.Column(db.String(30), default="service")
    description = db.Column(db.String(200), nullable=False)
    quantity = db.Column(db.Integer, default=1)
    unit_price = db.Column(db.Numeric(10, 2), nullable=False)
    gst_rate = db.Column(db.Numeric(5, 2), default=Decimal("18.00"))
    total = db.Column(db.Numeric(10, 2), nullable=False)


class CustomerApproval(db.Model):
    __tablename__ = "customer_approvals"
    id = db.Column(db.Integer, primary_key=True)
    quotation_id = db.Column(db.Integer, db.ForeignKey("repair_quotations.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    decision = db.Column(db.String(20), nullable=False)
    approved_amount = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    rejection_reason = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)


class RepairPhotograph(db.Model):
    __tablename__ = "repair_photographs"
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("service_bookings.id", ondelete="CASCADE"), nullable=False)
    stage_type = db.Column(db.String(20), default="before")
    image_path = db.Column(db.String(255), nullable=False)
    caption = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)


class TowingRequest(db.Model):
    __tablename__ = "towing_requests"
    id = db.Column(db.Integer, primary_key=True)
    towing_code = db.Column(db.String(40), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True)
    destination_garage_id = db.Column(db.Integer, db.ForeignKey("garages.id", ondelete="SET NULL"), nullable=True)
    emergency_type = db.Column(db.String(60), nullable=False)
    pickup_address = db.Column(db.Text, nullable=False)
    pickup_lat = db.Column(db.Float, nullable=True)
    pickup_lng = db.Column(db.Float, nullable=True)
    distance_km = db.Column(db.Float, nullable=True)
    eta_mins = db.Column(db.Integer, nullable=True)
    estimated_charge = db.Column(db.Numeric(10, 2), default=Decimal("500.00"))
    final_charge = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    assigned_operator_name = db.Column(db.String(120), nullable=True)
    assigned_operator_phone = db.Column(db.String(25), nullable=True)
    photos_json = db.Column(db.Text, default="[]")
    notes = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(60), default="Request submitted", nullable=False)
    last_reported_location = db.Column(db.String(255), nullable=True)
    last_location_at = db.Column(db.DateTime, nullable=True)
    linked_booking_id = db.Column(db.Integer, db.ForeignKey("service_bookings.id", ondelete="SET NULL"), nullable=True)
    payment_status = db.Column(db.String(30), default="Unpaid")
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    garage = db.relationship("Garage", lazy="joined")
    customer = db.relationship("User", lazy="joined")
    history = db.relationship("TowingStatusHistory", backref="towing_request", order_by="TowingStatusHistory.id", cascade="all, delete-orphan")


class TowingStatusHistory(db.Model):
    __tablename__ = "towing_status_history"
    id = db.Column(db.Integer, primary_key=True)
    towing_request_id = db.Column(db.Integer, db.ForeignKey("towing_requests.id", ondelete="CASCADE"), nullable=False)
    status = db.Column(db.String(60), nullable=False)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class TowingLocationUpdate(db.Model):
    __tablename__ = "towing_location_updates"
    id = db.Column(db.Integer, primary_key=True)
    towing_request_id = db.Column(db.Integer, db.ForeignKey("towing_requests.id", ondelete="CASCADE"), nullable=False)
    lat = db.Column(db.Float, nullable=False)
    lng = db.Column(db.Float, nullable=False)
    label = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class ProductCategory(db.Model):
    __tablename__ = "product_categories"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    slug = db.Column(db.String(100), unique=True, nullable=False)
    default_gst_rate = db.Column(db.Numeric(5, 2), default=Decimal("18.00"))
    icon = db.Column(db.String(50), default="fa-cog")


class Product(db.Model):
    __tablename__ = "products"
    id = db.Column(db.Integer, primary_key=True)
    seller_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    category_id = db.Column(db.Integer, db.ForeignKey("product_categories.id", ondelete="SET NULL"), nullable=True)
    name = db.Column(db.String(180), nullable=False)
    slug = db.Column(db.String(200), nullable=True)
    brand = db.Column(db.String(80), nullable=True)
    oem_part_number = db.Column(db.String(80), nullable=True, index=True)
    sku = db.Column(db.String(60), unique=True, nullable=True)
    description = db.Column(db.Text, nullable=True)
    selling_price = db.Column(db.Numeric(10, 2), nullable=False)
    mrp = db.Column(db.Numeric(10, 2), nullable=True)
    gst_rate = db.Column(db.Numeric(5, 2), default=Decimal("18.00"))
    warranty_months = db.Column(db.Integer, default=0)
    return_days = db.Column(db.Integer, default=7)
    delivery_days_est = db.Column(db.Integer, default=3)
    is_oem_verified = db.Column(db.Boolean, default=False)
    stock_quantity = db.Column(db.Integer, default=0, nullable=False)
    low_stock_threshold = db.Column(db.Integer, default=5)
    rating_avg = db.Column(db.Float, default=0)
    review_count = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)
    is_demo = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=utcnow)

    category = db.relationship("ProductCategory", lazy="joined")
    seller = db.relationship("User", lazy="joined")
    compatibilities = db.relationship("VehiclePartCompatibility", backref="product", cascade="all, delete-orphan")
    images = db.relationship("ProductImage", backref="product", cascade="all, delete-orphan")


class ProductImage(db.Model):
    __tablename__ = "product_images"
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    image_path = db.Column(db.String(255), nullable=False)
    is_primary = db.Column(db.Boolean, default=False)


class VehiclePartCompatibility(db.Model):
    __tablename__ = "vehicle_part_compatibility"
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    brand = db.Column(db.String(80), nullable=False)
    model = db.Column(db.String(80), nullable=True)
    variant = db.Column(db.String(80), nullable=True)
    fuel_type = db.Column(db.String(30), nullable=True)
    year_from = db.Column(db.Integer, nullable=True)
    year_to = db.Column(db.Integer, nullable=True)
    oem_part_number = db.Column(db.String(80), nullable=True)
    compatibility_status = db.Column(db.String(40), default="verified_compatible")
    notes = db.Column(db.Text, nullable=True)


class InventoryLog(db.Model):
    __tablename__ = "inventory_logs"
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    change_qty = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)


class Wishlist(db.Model):
    __tablename__ = "wishlists"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)
    __table_args__ = (db.UniqueConstraint("user_id", "product_id", name="uq_wishlist_user_prod"),)


class ShoppingCart(db.Model):
    __tablename__ = "shopping_carts"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)
    items = db.relationship("CartItem", backref="cart", cascade="all, delete-orphan")


class CartItem(db.Model):
    __tablename__ = "cart_items"
    id = db.Column(db.Integer, primary_key=True)
    cart_id = db.Column(db.Integer, db.ForeignKey("shopping_carts.id", ondelete="CASCADE"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    quantity = db.Column(db.Integer, default=1, nullable=False)
    product = db.relationship("Product", lazy="joined")


class Coupon(db.Model):
    __tablename__ = "coupons"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), unique=True, nullable=False)
    discount_type = db.Column(db.String(20), default="percent")
    discount_value = db.Column(db.Numeric(10, 2), nullable=False)
    min_order_amount = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    max_discount = db.Column(db.Numeric(10, 2), nullable=True)
    is_active = db.Column(db.Boolean, default=True)


class Order(db.Model):
    __tablename__ = "orders"
    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(40), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    subtotal = db.Column(db.Numeric(10, 2), nullable=False)
    tax_amount = db.Column(db.Numeric(10, 2), nullable=False)
    discount_amount = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    shipping_fee = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    total_amount = db.Column(db.Numeric(10, 2), nullable=False)
    coupon_code = db.Column(db.String(40), nullable=True)
    payment_method = db.Column(db.String(30), default="razorpay")
    payment_status = db.Column(db.String(30), default="pending")
    order_status = db.Column(db.String(40), default="placed")
    shipping_address_json = db.Column(db.Text, default="{}")
    billing_address_json = db.Column(db.Text, default="{}")
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    items = db.relationship("OrderItem", backref="order", cascade="all, delete-orphan")
    shipments = db.relationship("Shipment", backref="order", cascade="all, delete-orphan")


class OrderItem(db.Model):
    __tablename__ = "order_items"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    seller_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    product_name = db.Column(db.String(180), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Numeric(10, 2), nullable=False)
    gst_rate = db.Column(db.Numeric(5, 2), default=Decimal("18.00"))
    tax_amount = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    line_total = db.Column(db.Numeric(10, 2), nullable=False)
    warranty_months = db.Column(db.Integer, default=0)
    warranty_expiry = db.Column(db.String(20), nullable=True)


class Shipment(db.Model):
    __tablename__ = "shipments"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    seller_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    courier_partner = db.Column(db.String(80), default="Seller Dispatch")
    tracking_number = db.Column(db.String(80), nullable=True)
    current_stage = db.Column(db.String(60), default="Order placed")
    source = db.Column(db.String(40), default="seller_managed")
    last_location = db.Column(db.String(160), nullable=True)
    estimated_delivery_date = db.Column(db.String(20), nullable=True)
    last_updated_at = db.Column(db.DateTime, default=utcnow)
    events = db.relationship("ShipmentEvent", backref="shipment", order_by="ShipmentEvent.id", cascade="all, delete-orphan")


class ShipmentEvent(db.Model):
    __tablename__ = "shipment_events"
    id = db.Column(db.Integer, primary_key=True)
    shipment_id = db.Column(db.Integer, db.ForeignKey("shipments.id", ondelete="CASCADE"), nullable=False)
    stage = db.Column(db.String(60), nullable=False)
    location = db.Column(db.String(160), nullable=True)
    description = db.Column(db.Text, nullable=True)
    source = db.Column(db.String(40), default="seller_managed")
    event_time = db.Column(db.DateTime, default=utcnow)


class ReturnRequest(db.Model):
    __tablename__ = "return_requests"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    seller_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    request_type = db.Column(db.String(30), default="return")
    reason = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(40), default="Return requested")
    refund_amount = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    created_at = db.Column(db.DateTime, default=utcnow)


class Payment(db.Model):
    __tablename__ = "payments"
    id = db.Column(db.Integer, primary_key=True)
    payment_ref = db.Column(db.String(50), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    entity_type = db.Column(db.String(30), nullable=False)
    entity_id = db.Column(db.Integer, nullable=False)
    gateway = db.Column(db.String(40), default="razorpay_test")
    gateway_order_id = db.Column(db.String(80), nullable=True)
    gateway_payment_id = db.Column(db.String(80), nullable=True)
    gateway_signature = db.Column(db.String(200), nullable=True)
    idempotency_key = db.Column(db.String(80), unique=True, nullable=True)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    paid_amount = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    currency = db.Column(db.String(10), default="INR")
    status = db.Column(db.String(30), default="created")
    is_test_mode = db.Column(db.Boolean, default=True)
    merchant_user_id = db.Column(db.Integer, nullable=True)
    transfer_id = db.Column(db.String(80), nullable=True)
    transfer_status = db.Column(db.String(40), default="not_initiated")
    settlement_status = db.Column(db.String(40), default="pending")
    created_at = db.Column(db.DateTime, default=utcnow)


class Refund(db.Model):
    __tablename__ = "refunds"
    id = db.Column(db.Integer, primary_key=True)
    payment_id = db.Column(db.Integer, db.ForeignKey("payments.id", ondelete="CASCADE"), nullable=False)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id", ondelete="SET NULL"), nullable=True)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    reason = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(30), default="Refund initiated")
    created_at = db.Column(db.DateTime, default=utcnow)


class Invoice(db.Model):
    __tablename__ = "invoices"
    id = db.Column(db.Integer, primary_key=True)
    invoice_number = db.Column(db.String(50), unique=True, nullable=False)
    verify_token = db.Column(db.String(80), unique=True, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    entity_type = db.Column(db.String(30), nullable=False)
    entity_id = db.Column(db.Integer, nullable=False)
    subtotal = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    tax_amount = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    discount_amount = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    total_amount = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    payment_ref = db.Column(db.String(50), nullable=True)
    is_test_mode = db.Column(db.Boolean, default=True)
    merchant_user_id = db.Column(db.Integer, nullable=True)
    transfer_id = db.Column(db.String(80), nullable=True)
    transfer_status = db.Column(db.String(40), default="not_initiated")
    settlement_status = db.Column(db.String(40), default="pending")
    created_at = db.Column(db.DateTime, default=utcnow)
    items = db.relationship("InvoiceItem", backref="invoice", cascade="all, delete-orphan")


class InvoiceItem(db.Model):
    __tablename__ = "invoice_items"
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False)
    description = db.Column(db.String(200), nullable=False)
    quantity = db.Column(db.Integer, default=1)
    unit_price = db.Column(db.Numeric(10, 2), nullable=False)
    gst_rate = db.Column(db.Numeric(5, 2), default=Decimal("18.00"))
    tax_amount = db.Column(db.Numeric(10, 2), default=Decimal("0.00"))
    line_total = db.Column(db.Numeric(10, 2), nullable=False)


class Review(db.Model):
    __tablename__ = "reviews"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    target_type = db.Column(db.String(20), nullable=False)
    target_id = db.Column(db.Integer, nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    title = db.Column(db.String(160), nullable=True)
    comment = db.Column(db.Text, nullable=False)
    seller_reply = db.Column(db.Text, nullable=True)
    is_verified_purchase = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=utcnow)
    user = db.relationship("User", lazy="joined")


class Notification(db.Model):
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(160), nullable=True)
    message = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(40), default="system")
    link_url = db.Column(db.String(255), nullable=True)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=utcnow)


class NotificationPreference(db.Model):
    __tablename__ = "notification_preferences"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    email_enabled = db.Column(db.Boolean, default=True)
    in_app_enabled = db.Column(db.Boolean, default=True)
    browser_push_enabled = db.Column(db.Boolean, default=False)
    sms_enabled = db.Column(db.Boolean, default=False, nullable=False, server_default=false())


class SupportTicket(db.Model):
    __tablename__ = "support_tickets"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    subject = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(30), default="open")
    created_at = db.Column(db.DateTime, default=utcnow)


class Message(db.Model):
    __tablename__ = "messages"
    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    receiver_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    context_type = db.Column(db.String(30), nullable=True)
    context_id = db.Column(db.Integer, nullable=True)
    body = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=utcnow)


class WarrantyRecord(db.Model):
    __tablename__ = "warranty_records"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    item_name = db.Column(db.String(180), nullable=False)
    source_type = db.Column(db.String(30), default="order")
    source_id = db.Column(db.Integer, nullable=False)
    warranty_months = db.Column(db.Integer, default=12)
    expiry_date = db.Column(db.String(20), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)


class FavoriteGarage(db.Model):
    __tablename__ = "favorite_garages"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    garage_id = db.Column(db.Integer, db.ForeignKey("garages.id", ondelete="CASCADE"), nullable=False)


class RecentlyViewedProduct(db.Model):
    __tablename__ = "recently_viewed_products"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    viewed_at = db.Column(db.DateTime, default=utcnow)


class ChatbotLog(db.Model):
    __tablename__ = "chatbot_logs"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    language = db.Column(db.String(10), default="en")
    message = db.Column(db.Text, nullable=False)
    response = db.Column(db.Text, nullable=False)
    source = db.Column(db.String(40), default="rag")
    created_at = db.Column(db.DateTime, default=utcnow)


class AuditLog(db.Model):
    __tablename__ = "audit_logs"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=True)
    action = db.Column(db.String(80), nullable=False)
    entity_type = db.Column(db.String(50), nullable=True)
    entity_id = db.Column(db.Integer, nullable=True)
    details_json = db.Column(db.Text, default="{}")
    ip_address = db.Column(db.String(50), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)


class RewardTransaction(db.Model):
    """Immutable loyalty ledger: one award and one redemption per service booking."""
    __tablename__="reward_transactions"
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey("users.id",ondelete="CASCADE"),nullable=False,index=True)
    booking_id=db.Column(db.Integer,db.ForeignKey("service_bookings.id",ondelete="CASCADE"),nullable=False,index=True)
    kind=db.Column(db.String(24),nullable=False)
    points=db.Column(db.Integer,nullable=False)
    discount=db.Column(db.Numeric(10,2),nullable=False,default=Decimal("0.00"))
    created_at=db.Column(db.DateTime,nullable=False,default=utcnow)
    __table_args__=(db.UniqueConstraint("booking_id","kind",name="uq_reward_booking_kind"),)


class MerchantUPI(db.Model):
    __tablename__ = "merchant_upi"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    vpa = db.Column(db.String(80), nullable=False)
    payee = db.Column(db.String(70), nullable=False)


class DirectUPIConsent(db.Model):
    __tablename__ = "direct_upi_consent"
    user_id = db.Column(db.Integer, db.ForeignKey("merchant_upi.user_id", ondelete="CASCADE"), primary_key=True)
    activated_at = db.Column(db.DateTime, default=utcnow, nullable=False)
