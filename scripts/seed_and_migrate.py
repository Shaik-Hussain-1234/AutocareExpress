"""
scripts/seed_and_migrate.py – Initialize relational schema, migrate legacy baseline
records cleanly (excluding deprecated admin user), and optionally seed academic demo data.
"""

import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from auth_utils import hash_password, slugify
from extensions import db
from models import (
    AppointmentSlot,
    Coupon,
    CustomerProfile,
    Garage,
    MaintenanceRule,
    MechanicProfile,
    NotificationPreference,
    Product,
    ProductCategory,
    ProductImage,
    Review,
    SellerProfile,
    ServiceCatalog,
    User,
    Vehicle,
    VehiclePartCompatibility,
    VehicleSpecification,
)


def ensure_schema_columns():
    """Safely add new columns to existing SQLite/PostgreSQL tables without losing existing records."""
    from sqlalchemy import inspect, text
    inspector = inspect(db.engine)
    additions = {
        "notification_preferences": [("sms_enabled", "BOOLEAN NOT NULL DEFAULT FALSE")],
        "mechanic_profiles": [
            ("razorpay_account_id", "VARCHAR(80)"),
            ("kyc_status", "VARCHAR(30) DEFAULT 'not_started'"),
            ("settlement_status", "VARCHAR(30) DEFAULT 'unconnected'"),
        ],
        "seller_profiles": [
            ("lat", "FLOAT"),
            ("lng", "FLOAT"),
            ("opening_time", "VARCHAR(20) DEFAULT '09:00 AM'"),
            ("closing_time", "VARCHAR(20) DEFAULT '08:30 PM'"),
            ("delivery_available", "BOOLEAN DEFAULT TRUE"),
            ("pickup_available", "BOOLEAN DEFAULT TRUE"),
            ("cover_image", "VARCHAR(255)"),
            ("logo_image", "VARCHAR(255)"),
            ("product_categories_json", "TEXT DEFAULT '[]'"),
            ("razorpay_account_id", "VARCHAR(80)"),
            ("kyc_status", "VARCHAR(30) DEFAULT 'not_started'"),
            ("settlement_status", "VARCHAR(30) DEFAULT 'unconnected'"),
            ("is_demo", "BOOLEAN DEFAULT FALSE"),
        ],
        "vehicle_specifications": [
            ("battery_kwh", "FLOAT"),
            ("year_from", "INTEGER DEFAULT 2015"),
            ("year_to", "INTEGER DEFAULT 2026"),
            ("is_ev", "BOOLEAN DEFAULT FALSE"),
        ],
        "payments": [
            ("merchant_user_id", "INTEGER"),
            ("transfer_id", "VARCHAR(80)"),
            ("transfer_status", "VARCHAR(40) DEFAULT 'not_initiated'"),
            ("settlement_status", "VARCHAR(40) DEFAULT 'pending'"),
        ],
        "services": [
            ("is_package", "BOOLEAN DEFAULT FALSE"),
            ("inclusions_json", "TEXT DEFAULT '[]'"),
            ("exclusions_json", "TEXT DEFAULT '[]'"),
            ("warranty_info", "VARCHAR(120)"),
        ],
    }
    for table, cols in additions.items():
        if not inspector.has_table(table):
            continue
        existing = {c["name"] for c in inspector.get_columns(table)}
        for col_name, col_type in cols:
            if col_name not in existing:
                db.session.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type}"))
    db.session.commit()


def seed_reference_catalogs():
    """Seed non-demo reference catalogs required for the application to function."""
    services = [
        ("General Car Servicing", "general-car-servicing", "general", "Complete multi-point vehicle checkup, fluid top-ups & safety inspection", 1499, 90, 18, "fa-car"),
        ("Periodic Maintenance", "periodic-maintenance", "maintenance", "Manufacturer-scheduled 10,000 km / annual service package", 2999, 150, 18, "fa-calendar-check"),
        ("Engine Oil Replacement", "engine-oil-replacement", "maintenance", "Full synthetic 5W-30/5W-40 engine oil & OEM-grade oil filter replacement", 1299, 45, 18, "fa-oil-can"),
        ("Battery Inspection & Replacement", "battery-service", "electrical", "Load test, alternator charging check & terminal servicing", 699, 30, 18, "fa-car-battery"),
        ("Brake Inspection & Repair", "brake-repair", "brakes", "Brake pad/disc measurement, caliper cleaning & DOT-4 fluid bleed", 999, 60, 18, "fa-compact-disc"),
        ("Tyre Replacement", "tyre-replacement", "tyres", "Tubeless tyre mounting, valve check & nitrogen inflation", 799, 45, 18, "fa-circle-notch"),
        ("Wheel Alignment", "wheel-alignment", "tyres", "3D computerized 4-wheel camber/caster/toe alignment", 899, 45, 18, "fa-crosshairs"),
        ("Wheel Balancing", "wheel-balancing", "tyres", "Precision dynamic wheel balancing with weight calibration", 599, 35, 18, "fa-dharmachakra"),
        ("Air Conditioning Service", "ac-service", "ac", "AC gas recharge, condenser flush & cabin filter sanitization", 1699, 90, 18, "fa-snowflake"),
        ("Engine Inspection", "engine-inspection", "engine", "Comprehensive engine compression, belt, plug & leak diagnostics", 1499, 90, 18, "fa-cogs"),
        ("Transmission Service", "transmission-service", "transmission", "Manual/automatic gearbox fluid flush & clutch evaluation", 2499, 120, 18, "fa-sliders-h"),
        ("Suspension Repair", "suspension-repair", "suspension", "Shock absorber, strut, bush & lower-arm inspection and overhaul", 1999, 120, 18, "fa-arrows-alt-v"),
        ("Car Washing", "car-washing", "detailing", "Pressure foam wash, underbody rinse & microfibre dry", 499, 40, 18, "fa-shower"),
        ("Interior Cleaning", "interior-cleaning", "detailing", "Deep vacuuming, upholstery steam clean & dashboard conditioning", 999, 75, 18, "fa-couch"),
        ("Exterior Detailing", "exterior-detailing", "detailing", "Clay bar decontamination, dual-stage polish & ceramic wax coat", 2799, 180, 18, "fa-gem"),
        ("Dent Repair", "dent-repair", "bodywork", "Paintless dent pulling or panel reshaping & filler priming", 2499, 180, 18, "fa-hammer"),
        ("Scratch Repair", "scratch-repair", "bodywork", "Multi-stage wet sanding, colour-matched touch-up & clearcoat", 1799, 120, 18, "fa-eraser"),
        ("Painting", "painting", "bodywork", "Booth-baked OEM colour-matched panel repainting", 4499, 360, 18, "fa-paint-roller"),
        ("Electrical Repair", "electrical-repair", "electrical", "Wiring harness, starter, alternator, lighting & fuse diagnostics", 1199, 90, 18, "fa-bolt"),
        ("Emergency Breakdown Assistance", "emergency-breakdown", "emergency", "On-spot jump-start, flat-tyre rescue or emergency recovery", 999, 45, 18, "fa-truck-pickup"),
    ]
    for name, slug, cat, desc, price, dur, tax, icon in services:
        if not ServiceCatalog.query.filter_by(slug=slug).first():
            db.session.add(ServiceCatalog(
                name=name, slug=slug, category=cat, description=desc,
                base_price=Decimal(str(price)), duration_mins=dur,
                tax_rate=Decimal(str(tax)), icon=icon,
            ))

    packages = [
        ("Basic Service Package", "pkg-basic-service", "package", "Essential periodic inspection, oil check & exterior wash", 1499, 90, [
            "Engine oil inspection & top-up", "Oil filter inspection", "Air filter cleaning",
            "Brake inspection", "Coolant & battery inspection", "Tyre pressure check", "Exterior wash & digital inspection report"
        ], ["Major part replacements", "Synthetic oil upgrade"]),
        ("Standard General Service Package", "pkg-standard-service", "package", "Complete 10,000 km oil & filter replacement with 18-point check", 2499, 150, [
            "Engine oil replacement", "Oil filter replacement", "Air filter cleaning", "Cabin filter inspection",
            "Brake pad & fluid inspection", "Battery health, steering & suspension check", "Exterior wash, interior vacuum & road test"
        ], ["Brake pad replacement", "Wheel alignment"]),
        ("Comprehensive Service Package", "pkg-comprehensive-service", "package", "Full multi-system service including alignment, balancing & AC check", 4999, 240, [
            "All Standard Service inclusions", "Air filter & cabin filter replacement", "Detailed engine diagnostics",
            "Brake cleaning", "Wheel alignment & wheel balancing", "AC performance & transmission fluid inspection", "Battery load testing & underbody check"
        ], ["Bodywork & painting", "AC refrigerant refill"]),
        ("Premium Service Package", "pkg-premium-service", "package", "Flagship care with detailing, diagnostics & pickup/drop support", 7999, 300, [
            "All Comprehensive Service inclusions", "Premium synthetic engine oil", "Detailed interior cleaning & exterior polish",
            "Underbody wash & paint assessment", "Detailed digital health report", "Pickup & drop where available"
        ], ["Accidental panel replacement"]),
    ]
    for name, slug, cat, desc, price, dur, inc, exc in packages:
        row = ServiceCatalog.query.filter_by(slug=slug).first()
        if not row:
            row = ServiceCatalog(name=name, slug=slug, category=cat, description=desc, base_price=Decimal(str(price)), duration_mins=dur, tax_rate=Decimal("18.00"), icon="fa-box-open", is_package=True)
            db.session.add(row)
        row.is_package = True
        row.inclusions_json = json.dumps(inc)
        row.exclusions_json = json.dumps(exc)

    ev_services = [
        ("EV Diagnostic Assessment", "ev-diagnostics", "ev", "High-voltage system scan & thermal check by qualified EV technicians", 1499, 60, "fa-charging-station"),
        ("EV Charging Port & Cable Inspection", "ev-charging-inspection", "ev", "CCS2/Type-2 charging port, interlock & onboard charger check", 899, 45, "fa-plug"),
        ("EV Thermal & Coolant Inspection", "ev-thermal-inspection", "ev", "Battery thermal management coolant loop & pump check", 1199, 60, "fa-thermometer-half"),
    ]
    for name, slug, cat, desc, price, dur, icon in ev_services:
        if not ServiceCatalog.query.filter_by(slug=slug).first():
            db.session.add(ServiceCatalog(name=name, slug=slug, category=cat, description=desc, base_price=Decimal(str(price)), duration_mins=dur, tax_rate=Decimal("18.00"), icon=icon))

    rules = [
        ("engine", "Engine Maintenance", 15000, 365, "Full engine belt, gasket, mount & spark performance inspection", "fa-cogs", 1200, 3500, "engine-inspection"),
        ("engine_oil", "Engine Oil", 10000, 365, "Replace engine oil and oil filter per manufacturer interval", "fa-oil-can", 900, 2200, "engine-oil-replacement"),
        ("battery", "Battery", None, 1095, "Load-test battery health and replace every 3 years or if weak", "fa-car-battery", 3500, 6500, "battery-service"),
        ("brakes", "Brake System", 30000, 730, "Inspect brake pads, rotors, calipers and DOT-4 fluid", "fa-compact-disc", 1500, 4800, "brake-repair"),
        ("tyres", "Tyres", 40000, 1460, "Check tread depth (>=1.6mm), rotation & alignment", "fa-circle-notch", 3500, 16000, "tyre-replacement"),
        ("cooling", "Cooling System", 40000, 730, "Flush radiator coolant and inspect hoses & thermostat", "fa-thermometer-half", 800, 2200, "general-car-servicing"),
        ("transmission", "Transmission", 50000, 1095, "Inspect clutch & replace gearbox/ATF fluid", "fa-sliders-h", 1800, 5000, "transmission-service"),
        ("suspension", "Suspension", 40000, 1095, "Check shock absorbers, struts, ball joints & bushings", "fa-arrows-alt-v", 2000, 7500, "suspension-repair"),
        ("ac", "Air Conditioning", 20000, 365, "Check refrigerant pressure, compressor & cooling coil", "fa-snowflake", 1200, 3000, "ac-service"),
        ("air_filters", "Air Filters", 15000, 365, "Replace engine air filter & cabin HEPA filter", "fa-wind", 450, 1200, "periodic-maintenance"),
        ("electrical", "Electrical System", 20000, 365, "Inspect headlights, tail lights, alternator & wiring", "fa-bolt", 600, 2500, "electrical-repair"),
        ("general", "General Maintenance", 10000, 365, "Comprehensive 40-point periodic safety & fluid service", "fa-wrench", 1499, 4999, "general-car-servicing"),
    ]
    for comp, dname, ikm, idays, desc, icon, cmin, cmax, slug in rules:
        if not MaintenanceRule.query.filter_by(component=comp).first():
            db.session.add(MaintenanceRule(
                component=comp, display_name=dname, interval_km=ikm, interval_days=idays,
                description=desc, icon=icon, estimated_cost_min=Decimal(str(cmin)),
                estimated_cost_max=Decimal(str(cmax)), recommended_service_slug=slug,
            ))

    # Realistic Indian GST rates by HSN category (18% vs 28% for batteries/tyres/auto components)
    categories = [
        ("Engine Components", "engine-components", 28, "fa-cogs"),
        ("Engine Oils & Lubricants", "engine-oils-lubricants", 18, "fa-oil-can"),
        ("Oil Filters", "oil-filters", 18, "fa-filter"),
        ("Air Filters", "air-filters", 18, "fa-wind"),
        ("Fuel Filters", "fuel-filters", 18, "fa-gas-pump"),
        ("Brake Pads", "brake-pads", 28, "fa-compact-disc"),
        ("Brake Discs", "brake-discs", 28, "fa-dot-circle"),
        ("Batteries", "batteries", 28, "fa-car-battery"),
        ("Tyres", "tyres", 28, "fa-circle-notch"),
        ("Wheels", "wheels", 28, "fa-dharmachakra"),
        ("Suspension Components", "suspension-components", 28, "fa-arrows-alt-v"),
        ("Clutch Components", "clutch-components", 28, "fa-cog"),
        ("Transmission Components", "transmission-components", 28, "fa-sliders-h"),
        ("Cooling System Components", "cooling-system-components", 28, "fa-thermometer-half"),
        ("Radiators", "radiators", 28, "fa-temperature-low"),
        ("Headlights", "headlights", 28, "fa-lightbulb"),
        ("Tail Lights", "tail-lights", 28, "fa-traffic-light"),
        ("Electrical Components", "electrical-components", 18, "fa-bolt"),
        ("Wiper Blades", "wiper-blades", 18, "fa-tint"),
        ("Car Accessories", "car-accessories", 18, "fa-car"),
        ("Interior Accessories", "interior-accessories", 18, "fa-couch"),
        ("Exterior Accessories", "exterior-accessories", 18, "fa-shield-alt"),
        ("Car Cleaning Products", "car-cleaning-products", 18, "fa-spray-can"),
        ("EV Accessories", "ev-accessories", 18, "fa-charging-station"),
    ]
    for name, slug, gst, icon in categories:
        if not ProductCategory.query.filter_by(slug=slug).first():
            db.session.add(ProductCategory(name=name, slug=slug, default_gst_rate=Decimal(str(gst)), icon=icon))

    specs = [
        # Maruti Suzuki (16 models)
        ("Maruti Suzuki", "Alto", "Std / LXi", "petrol", "manual", 796, None, 2010, 2023, False),
        ("Maruti Suzuki", "Alto K10", "VXi+", "petrol", "amt", 998, None, 2014, 2026, False),
        ("Maruti Suzuki", "Swift", "VXi", "petrol", "manual", 1197, None, 2015, 2026, False),
        ("Maruti Suzuki", "Swift", "ZXi+ AMT", "petrol", "amt", 1197, None, 2018, 2026, False),
        ("Maruti Suzuki", "Dzire", "ZXi", "petrol", "manual", 1197, None, 2017, 2026, False),
        ("Maruti Suzuki", "Baleno", "Zeta", "petrol", "manual", 1197, None, 2015, 2026, False),
        ("Maruti Suzuki", "WagonR", "VXi CNG", "cng", "manual", 998, None, 2018, 2026, False),
        ("Maruti Suzuki", "Brezza", "ZXi+ AT", "petrol", "automatic", 1462, None, 2016, 2026, False),
        ("Maruti Suzuki", "Fronx", "Alpha Turbo", "petrol", "automatic", 998, None, 2023, 2026, False),
        ("Maruti Suzuki", "Grand Vitara", "Alpha+ Hybrid", "hybrid", "e-cvt", 1490, None, 2022, 2026, False),
        ("Maruti Suzuki", "Ertiga", "ZXi CNG", "cng", "manual", 1462, None, 2018, 2026, False),
        ("Maruti Suzuki", "XL6", "Alpha AT", "petrol", "automatic", 1462, None, 2019, 2026, False),
        ("Maruti Suzuki", "Jimny", "Alpha 4WD", "petrol", "automatic", 1462, None, 2023, 2026, False),
        ("Maruti Suzuki", "Celerio", "ZXi+", "petrol", "amt", 998, None, 2015, 2026, False),
        ("Maruti Suzuki", "Ignis", "Alpha", "petrol", "manual", 1197, None, 2017, 2026, False),
        ("Maruti Suzuki", "S-Presso", "VXi+", "petrol", "amt", 998, None, 2019, 2026, False),
        ("Maruti Suzuki", "Ciaz", "Alpha", "petrol", "automatic", 1462, None, 2014, 2025, False),
        # Hyundai (12 models)
        ("Hyundai", "i10", "Magna", "petrol", "manual", 1197, None, 2008, 2017, False),
        ("Hyundai", "Grand i10 Nios", "Sportz", "petrol", "amt", 1197, None, 2019, 2026, False),
        ("Hyundai", "i20", "Sportz", "petrol", "manual", 1197, None, 2015, 2026, False),
        ("Hyundai", "i20", "Asta (O) DCT", "petrol", "dct", 998, None, 2020, 2026, False),
        ("Hyundai", "Verna", "SX(O) Turbo", "petrol", "dct", 1482, None, 2017, 2026, False),
        ("Hyundai", "Creta", "SX Diesel", "diesel", "automatic", 1493, None, 2015, 2026, False),
        ("Hyundai", "Creta", "SX(O) Petrol", "petrol", "cvt", 1497, None, 2020, 2026, False),
        ("Hyundai", "Venue", "SX(O) DCT", "petrol", "dct", 998, None, 2019, 2026, False),
        ("Hyundai", "Exter", "SX(O) Connect", "petrol", "amt", 1197, None, 2023, 2026, False),
        ("Hyundai", "Alcazar", "Signature Diesel", "diesel", "automatic", 1493, None, 2021, 2026, False),
        ("Hyundai", "Tucson", "Signature 4WD", "diesel", "automatic", 1997, None, 2016, 2026, False),
        ("Hyundai", "Ioniq 5", "RWD Long Range", "electric", "single-speed ev", None, 72.6, 2023, 2026, True),
        ("Hyundai", "Creta Electric", "Excellence LR", "electric", "single-speed ev", None, 51.4, 2025, 2026, True),
        ("Hyundai", "Kona Electric", "Premium", "electric", "single-speed ev", None, 39.2, 2019, 2024, True),
        # Tata Motors (14 models)
        ("Tata Motors", "Tiago", "XZ+", "petrol", "amt", 1199, None, 2016, 2026, False),
        ("Tata Motors", "Tigor", "XZ+ CNG", "cng", "manual", 1199, None, 2017, 2026, False),
        ("Tata Motors", "Altroz", "XZ+ Diesel", "diesel", "manual", 1497, None, 2020, 2026, False),
        ("Tata Motors", "Punch", "Creative+", "petrol", "amt", 1199, None, 2021, 2026, False),
        ("Tata Motors", "Nexon", "XZ+ Petrol", "petrol", "dct", 1199, None, 2017, 2026, False),
        ("Tata Motors", "Nexon", "XZ+ Diesel", "diesel", "manual", 1497, None, 2017, 2026, False),
        ("Tata Motors", "Harrier", "Fearless+ Dark", "diesel", "automatic", 1956, None, 2019, 2026, False),
        ("Tata Motors", "Safari", "Accomplished+", "diesel", "automatic", 1956, None, 2021, 2026, False),
        ("Tata Motors", "Curvv", "Accomplished+ S", "petrol", "dct", 1199, None, 2024, 2026, False),
        ("Tata Motors", "Tiago EV", "XZ+ Tech Lux", "electric", "single-speed ev", None, 24.0, 2022, 2026, True),
        ("Tata Motors", "Tigor EV", "XZ+ Lux", "electric", "single-speed ev", None, 26.0, 2021, 2026, True),
        ("Tata Motors", "Punch EV", "Empowered+ LR", "electric", "single-speed ev", None, 35.0, 2024, 2026, True),
        ("Tata Motors", "Nexon EV", "Empowered+ LR", "electric", "single-speed ev", None, 45.0, 2020, 2026, True),
        ("Tata Motors", "Curvv EV", "Empowered+ A", "electric", "single-speed ev", None, 55.0, 2024, 2026, True),
        ("Tata Motors", "Harrier EV", "Empowered AWD", "electric", "single-speed ev", None, 65.0, 2025, 2026, True),
        # Mahindra (13 models)
        ("Mahindra", "Thar", "LX 4WD Diesel", "diesel", "automatic", 2184, None, 2020, 2026, False),
        ("Mahindra", "Thar Roxx", "AX7L 4WD", "diesel", "automatic", 2184, None, 2024, 2026, False),
        ("Mahindra", "Scorpio Classic", "S11", "diesel", "manual", 2184, None, 2014, 2026, False),
        ("Mahindra", "Scorpio N", "Z8L 4XPLOR", "diesel", "automatic", 2198, None, 2022, 2026, False),
        ("Mahindra", "XUV300", "W8(O)", "diesel", "amt", 1497, None, 2019, 2024, False),
        ("Mahindra", "XUV 3XO", "AX7L Turbo", "petrol", "automatic", 1197, None, 2024, 2026, False),
        ("Mahindra", "XUV500", "W11(O)", "diesel", "automatic", 2179, None, 2011, 2021, False),
        ("Mahindra", "XUV700", "AX7L Diesel", "diesel", "automatic", 2184, None, 2021, 2026, False),
        ("Mahindra", "Bolero", "B6(O)", "diesel", "manual", 1493, None, 2012, 2026, False),
        ("Mahindra", "Bolero Neo", "N10(O)", "diesel", "manual", 1493, None, 2021, 2026, False),
        ("Mahindra", "XUV400", "EL Pro", "electric", "single-speed ev", None, 39.4, 2023, 2026, True),
        ("Mahindra", "BE 6", "Pack Three", "electric", "single-speed ev", None, 79.0, 2025, 2026, True),
        ("Mahindra", "XEV 9e", "Pack Three", "electric", "single-speed ev", None, 79.0, 2025, 2026, True),
        # Honda (10 models)
        ("Honda", "City", "VX CVT", "petrol", "cvt", 1498, None, 2014, 2026, False),
        ("Honda", "City e:HEV", "ZX Hybrid", "hybrid", "e-cvt", 1498, None, 2022, 2026, False),
        ("Honda", "Amaze", "VX CVT", "petrol", "cvt", 1199, None, 2013, 2026, False),
        ("Honda", "Elevate", "ZX CVT", "petrol", "cvt", 1498, None, 2023, 2026, False),
        ("Honda", "Jazz", "ZX CVT", "petrol", "cvt", 1199, None, 2015, 2023, False),
        ("Honda", "WR-V", "VX Diesel", "diesel", "manual", 1498, None, 2017, 2023, False),
        ("Honda", "Civic", "ZX CVT", "petrol", "cvt", 1799, None, 2019, 2021, False),
        ("Honda", "Accord", "Hybrid", "hybrid", "e-cvt", 1993, None, 2016, 2020, False),
        ("Honda", "Brio", "VX", "petrol", "manual", 1198, None, 2011, 2019, False),
        ("Honda", "Mobilio", "RS Diesel", "diesel", "manual", 1498, None, 2014, 2017, False),
        # Toyota (11 models)
        ("Toyota", "Innova", "2.5 V", "diesel", "manual", 2494, None, 2005, 2016, False),
        ("Toyota", "Innova Crysta", "2.4 GX", "diesel", "manual", 2393, None, 2016, 2026, False),
        ("Toyota", "Innova Hycross", "ZX(O) Hybrid", "hybrid", "e-cvt", 1987, None, 2022, 2026, False),
        ("Toyota", "Fortuner", "Legender 4x4", "diesel", "automatic", 2755, None, 2016, 2026, False),
        ("Toyota", "Glanza", "V AMT", "petrol", "amt", 1197, None, 2019, 2026, False),
        ("Toyota", "Urban Cruiser Hyryder", "V Hybrid", "hybrid", "e-cvt", 1490, None, 2022, 2026, False),
        ("Toyota", "Rumion", "V AT", "petrol", "automatic", 1462, None, 2023, 2026, False),
        ("Toyota", "Hilux", "High AT", "diesel", "automatic", 2755, None, 2022, 2026, False),
        ("Toyota", "Camry", "Elegance Hybrid", "hybrid", "e-cvt", 2487, None, 2019, 2026, False),
        ("Toyota", "Etios", "VX", "petrol", "manual", 1496, None, 2010, 2020, False),
        ("Toyota", "Urban Cruiser Taisor", "V Turbo", "petrol", "automatic", 998, None, 2024, 2026, False),
        # Kia (7 models)
        ("Kia", "Seltos", "GTX+ DCT", "petrol", "dct", 1482, None, 2019, 2026, False),
        ("Kia", "Sonet", "HTX Diesel AT", "diesel", "automatic", 1493, None, 2020, 2026, False),
        ("Kia", "Carens", "Luxury Plus", "petrol", "dct", 1482, None, 2022, 2026, False),
        ("Kia", "Carnival", "Limousine+", "diesel", "automatic", 2151, None, 2020, 2026, False),
        ("Kia", "Syros", "HTX+ DCT", "petrol", "dct", 998, None, 2025, 2026, False),
        ("Kia", "EV6", "GT-Line AWD", "electric", "single-speed ev", None, 77.4, 2022, 2026, True),
        ("Kia", "EV9", "GT-Line AWD", "electric", "single-speed ev", None, 99.8, 2024, 2026, True),
        # MG Motor (7 models)
        ("MG Motor", "Hector", "Savvy Pro CVT", "petrol", "cvt", 1451, None, 2019, 2026, False),
        ("MG Motor", "Hector Plus", "Sharp Pro Diesel", "diesel", "manual", 1956, None, 2020, 2026, False),
        ("MG Motor", "Astor", "Savvy Pro", "petrol", "cvt", 1498, None, 2021, 2026, False),
        ("MG Motor", "Gloster", "Savvy 4WD", "diesel", "automatic", 1996, None, 2020, 2026, False),
        ("MG Motor", "ZS EV", "Essence", "electric", "single-speed ev", None, 50.3, 2020, 2026, True),
        ("MG Motor", "Comet EV", "Exclusive", "electric", "single-speed ev", None, 17.3, 2023, 2026, True),
        ("MG Motor", "Windsor EV", "Essence Pro", "electric", "single-speed ev", None, 38.0, 2024, 2026, True),
        # BYD (4 models)
        ("BYD", "Atto 3", "Superior", "electric", "single-speed ev", None, 60.48, 2022, 2026, True),
        ("BYD", "Seal", "Performance AWD", "electric", "single-speed ev", None, 82.56, 2024, 2026, True),
        ("BYD", "eMAX 7", "Superior", "electric", "single-speed ev", None, 71.8, 2024, 2026, True),
        ("BYD", "Sealion 7", "Performance", "electric", "single-speed ev", None, 82.56, 2025, 2026, True),
        # Renault, Nissan, VW, Skoda, Citroen, Jeep, Ford, Chevrolet, Fiat, Datsun, Isuzu, Force, Luxury
        ("Renault", "Kwid", "Climber", "petrol", "amt", 999, None, 2015, 2026, False),
        ("Renault", "Triber", "RXZ", "petrol", "amt", 999, None, 2019, 2026, False),
        ("Renault", "Kiger", "RXZ Turbo CVT", "petrol", "cvt", 999, None, 2021, 2026, False),
        ("Nissan", "Magnite", "Tekna+ CVT", "petrol", "cvt", 999, None, 2020, 2026, False),
        ("Volkswagen", "Polo", "GT TSI", "petrol", "automatic", 999, None, 2010, 2022, False),
        ("Volkswagen", "Virtus", "GT Plus DSG", "petrol", "dct", 1498, None, 2022, 2026, False),
        ("Volkswagen", "Taigun", "GT Plus DSG", "petrol", "dct", 1498, None, 2021, 2026, False),
        ("Skoda", "Kushaq", "Monte Carlo DSG", "petrol", "dct", 1498, None, 2021, 2026, False),
        ("Skoda", "Slavia", "Style 1.5 DSG", "petrol", "dct", 1498, None, 2022, 2026, False),
        ("Skoda", "Kodiaq", "L&K 4x4", "petrol", "dct", 1984, None, 2017, 2026, False),
        ("Citroen", "C3", "Shine Turbo", "petrol", "automatic", 1199, None, 2022, 2026, False),
        ("Citroen", "eC3", "Shine", "electric", "single-speed ev", None, 29.2, 2023, 2026, True),
        ("Citroen", "Basalt", "Max Turbo AT", "petrol", "automatic", 1199, None, 2024, 2026, False),
        ("Jeep", "Compass", "Model S 4x4", "diesel", "automatic", 1956, None, 2017, 2026, False),
        ("Jeep", "Meridian", "Overland 4x4", "diesel", "automatic", 1956, None, 2022, 2026, False),
        ("Ford", "EcoSport", "Titanium+ TDCi", "diesel", "manual", 1498, None, 2013, 2021, False),
        ("Ford", "Endeavour", "Titanium+ 4x4", "diesel", "automatic", 1996, None, 2016, 2021, False),
        ("Chevrolet", "Beat", "LTZ Diesel", "diesel", "manual", 936, None, 2010, 2017, False),
        ("Fiat", "Punto Evo", "90HP Emotion", "diesel", "manual", 1248, None, 2014, 2019, False),
        ("Datsun", "GO+", "T(O) CVT", "petrol", "cvt", 1198, None, 2015, 2022, False),
        ("Isuzu", "D-Max V-Cross", "Z Prestige 4x4", "diesel", "automatic", 1898, None, 2016, 2026, False),
        ("Force Motors", "Gurkha", "5-Door 4x4", "diesel", "manual", 2596, None, 2021, 2026, False),
        ("BMW", "3 Series Gran Limousine", "330Li M Sport", "petrol", "automatic", 1998, None, 2021, 2026, False),
        ("BMW", "X1", "sDrive18d M Sport", "diesel", "automatic", 1995, None, 2016, 2026, False),
        ("Mercedes-Benz", "C-Class", "C200", "petrol", "automatic", 1496, None, 2018, 2026, False),
        ("Mercedes-Benz", "GLA", "220d 4MATIC", "diesel", "automatic", 1950, None, 2015, 2026, False),
        ("Audi", "A4", "Technology", "petrol", "dct", 1984, None, 2016, 2026, False),
        ("Audi", "Q3", "Technology Quattro", "petrol", "dct", 1984, None, 2015, 2026, False),
        ("Volvo", "XC40 Recharge", "Twin Motor", "electric", "single-speed ev", None, 78.0, 2022, 2026, True),
        ("Jaguar", "F-Pace", "R-Dynamic S", "diesel", "automatic", 1997, None, 2017, 2025, False),
        ("Land Rover", "Defender", "110 HSE", "diesel", "automatic", 2997, None, 2020, 2026, False),
        ("Lexus", "ES 300h", "Luxury", "hybrid", "e-cvt", 2487, None, 2018, 2026, False),
        ("MINI", "Cooper S", "3-Door", "petrol", "dct", 1998, None, 2018, 2026, False),
        ("Porsche", "Cayenne", "Standard", "petrol", "automatic", 2995, None, 2018, 2026, False),
    ]
    existing_specs = {(r.brand, r.model, r.variant) for r in VehicleSpecification.query.all()}
    for b, m, v, f, t, cc, bkwh, yf, yt, is_ev in specs:
        if (b, m, v) not in existing_specs:
            db.session.add(VehicleSpecification(
                brand=b, model=m, variant=v, fuel_type=f, transmission_type=t,
                engine_cc=cc, battery_kwh=bkwh, year_from=yf, year_to=yt, is_ev=is_ev,
                service_interval_km=10000, service_interval_days=365,
            ))

    if not Coupon.query.filter_by(code="AUTOCARE10").first():
        db.session.add(Coupon(
            code="AUTOCARE10", discount_type="percent", discount_value=Decimal("10.00"),
            min_order_amount=Decimal("1000.00"), max_discount=Decimal("500.00"), is_active=True
        ))
    if not Coupon.query.filter_by(code="FIRST200").first():
        db.session.add(Coupon(
            code="FIRST200", discount_type="flat", discount_value=Decimal("200.00"),
            min_order_amount=Decimal("1500.00"), is_active=True
        ))

    db.session.commit()


def migrate_legacy_sqlite(orig_db_path: str):
    """Preserve non-admin users from the original database.db if present."""
    if not os.path.exists(orig_db_path):
        return
    conn = sqlite3.connect(orig_db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("SELECT * FROM users WHERE role != 'admin'").fetchall()
        for r in rows:
            email = (r["email"] or "").lower()
            if not email or User.query.filter_by(email=email).first():
                continue
            u = User(
                name=r["name"],
                email=email,
                phone=r["phone"],
                address=r["address"] if "address" in r.keys() else None,
                password_hash=r["password"],
                role="customer",
                is_verified=bool(r["is_verified"]),
            )
            db.session.add(u)
            db.session.flush()
            db.session.add(CustomerProfile(user_id=u.id))
            db.session.add(NotificationPreference(user_id=u.id))
        db.session.commit()
    except Exception:
        db.session.rollback()
    finally:
        conn.close()


def seed_demo_data():
    """
    Optional academic demonstration dataset (clearly marked is_demo=True).
    Creates realistic customer, verified mechanics/garages with towing,
    verified spare parts sellers, compatible products, and sample vehicle.
    """
    # Demo Customer
    cust = User.query.filter_by(email="customer.demo@autocare.in").first()
    if not cust:
        cust = User(
            name="Aarav Sharma",
            email="customer.demo@autocare.in",
            phone="9876543210",
            address="Plot 42, Jubilee Hills, Hyderabad, Telangana 500033",
            password_hash=hash_password("Demo@1234"),
            role="customer",
            is_verified=True,
            loyalty_points=250,
        )
        db.session.add(cust)
        db.session.flush()
        db.session.add(CustomerProfile(user_id=cust.id, emergency_contact_name="Priya Sharma", emergency_contact_phone="9876543211"))
        db.session.add(NotificationPreference(user_id=cust.id))

    # Demo Mechanics & Garages (Hyderabad, Bangalore, Chennai)
    garages_seed = [
        ("mech1.demo@autocare.in", "Vikram Reddy", "9848011223", "Apex AutoCare Hub – Banjara Hills", "Road No. 12, Banjara Hills, Hyderabad", "Hyderabad", "Telangana", "500034", 17.4126, 78.4482, True, ["Engine Diagnostics", "Brake Overhaul", "AC Service", "24x7 Towing"]),
        ("mech4.demo@autocare.in", "Farhan Siddiqui", "9849011882", "Deccan Precision Garage – Langar Houz", "Main Road, Langar Houz, Hyderabad", "Hyderabad", "Telangana", "500008", 17.3728, 78.4197, True, ["Periodic Maintenance", "Brake Service", "Car Washing", "EV Service", "24x7 Towing"]),
        ("mech5.demo@autocare.in", "Mahesh Goud", "9848022993", "EastGate Multi-Brand Auto – Uppal", "Warangal Highway, Uppal, Hyderabad", "Hyderabad", "Telangana", "500039", 17.4058, 78.5591, True, ["Engine Repair", "Denting & Painting", "Wheel Alignment", "24x7 Towing"]),
        ("mech2.demo@autocare.in", "Karthik Nair", "9845022334", "Precision Motors & Bodyworks – Koramangala", "80 Feet Road, Koramangala 4th Block, Bangalore", "Bangalore", "Karnataka", "560034", 12.9352, 77.6245, True, ["Bodywork & Painting", "Suspension", "Periodic Maintenance", "Flatbed Towing"]),
        ("mech3.demo@autocare.in", "Suresh Babu", "9840033445", "MetroDrive Service Centre – Anna Nagar", "2nd Avenue, Anna Nagar East, Chennai", "Chennai", "Tamil Nadu", "600102", 13.0850, 80.2101, False, ["Car Wash & Detailing", "Tyres & Alignment", "Electrical Repair"]),
    ]
    created_garages = []
    for email, mname, phone, gname, addr, city, state, pin, lat, lng, towing, specs in garages_seed:
        mu = User.query.filter_by(email=email).first()
        if not mu:
            mu = User(name=mname, email=email, phone=phone, address=addr, password_hash=hash_password("Demo@1234"), role="mechanic", is_verified=True)
            db.session.add(mu)
            db.session.flush()
            db.session.add(NotificationPreference(user_id=mu.id))
            mp = MechanicProfile(
                user_id=mu.id, business_reg_number=f"GAR-{pin}", gst_number="36AABCA1234F1Z5",
                years_experience=8, specializations_json=json.dumps(specs), verification_status="verified"
            )
            db.session.add(mp)
            db.session.flush()
            g = Garage(
                mechanic_profile_id=mp.id, owner_user_id=mu.id, name=gname, address=addr,
                city=city, state=state, pincode=pin, phone=phone, email=email, lat=lat, lng=lng,
                offers_towing=towing, towing_base_charge=Decimal("600.00"), towing_per_km_charge=Decimal("40.00"),
                specializations_json=json.dumps(specs), rating_avg=4.7, review_count=12,
                is_available=True, is_verified=True, is_demo=True
            )
            db.session.add(g)
            db.session.flush()
            created_garages.append(g)

            # Seed appointment slots for next 7 days
            today = datetime.now(timezone.utc).date()
            for d in range(7):
                sdate = (today + timedelta(days=d)).isoformat()
                for stime in ["09:00 AM", "11:00 AM", "02:00 PM", "04:00 PM"]:
                    db.session.add(AppointmentSlot(garage_id=g.id, slot_date=sdate, slot_time=stime, max_capacity=3))

    # 8 Demonstration Spare Parts Shops across India (clearly marked is_demo=True)
    demo_shops = [
        ("seller1.demo@autocare.in", "Rohan Patel", "9820044556", "GenuineDrive Spares India", "Shop 14, Lamington Road Auto Hub, Mumbai", "Mumbai", "Maharashtra", "400004", 18.9602, 72.8162, "27AABCG5678H1Z9", True, True),
        ("seller2.demo@autocare.in", "Sandeep Kulkarni", "9849055667", "Deccan Auto Spares & Lubricants", "12-4-88, Minister Road, Secunderabad, Hyderabad", "Hyderabad", "Telangana", "500003", 17.4344, 78.4867, "36AABCD1122K1Z1", True, True),
        ("seller3.demo@autocare.in", "Arjun Gowda", "9845066778", "SiliconCity OEM Parts Hub", "No. 45, JC Road Auto Market, Bengaluru", "Bengaluru", "Karnataka", "560002", 12.9611, 77.5844, "29AABCS3344L1Z2", True, True),
        ("seller4.demo@autocare.in", "Karthik Subramanian", "9840077889", "Marina Bay Auto Components", "88, Whites Road, Royapettah, Chennai", "Chennai", "Tamil Nadu", "600014", 13.0569, 80.2588, "33AABCM5566M1Z3", True, True),
        ("seller5.demo@autocare.in", "Vikramjit Singh", "9811088990", "Capital Motor Spares – Kashmere Gate", "Shop 210, Guru Nanak Auto Market, Delhi", "New Delhi", "Delhi", "110006", 28.6675, 77.2282, "07AABCC7788N1Z4", True, True),
        ("seller6.demo@autocare.in", "Prashant Deshmukh", "9822099001", "Sahyadri Auto & EV Parts", "Plot 9, Nana Peth Auto Bazaar, Pune", "Pune", "Maharashtra", "411002", 18.5146, 73.8669, "27AABCS9900P1Z5", True, True),
        ("seller7.demo@autocare.in", "Nikhil Mehta", "9825011223", "Gujarat Highway Tyres & Batteries", "19, Mirzapur Auto Market, Ahmedabad", "Ahmedabad", "Gujarat", "380001", 23.0300, 72.5830, "24AABCG2233Q1Z6", True, False),
        ("seller8.demo@autocare.in", "Sourav Chatterjee", "9830022334", "Bengal Metro Auto Spares", "42, Mullick Bazar, Kolkata", "Kolkata", "West Bengal", "700017", 22.5480, 88.3650, "19AABCB4455R1Z7", True, True),
    ]
    seller_users = []
    for email, sname, phone, stname, addr, city, state, pin, lat, lng, gst, deliv, pick in demo_shops:
        su = User.query.filter_by(email=email).first()
        if not su:
            su = User(name=sname, email=email, phone=phone, address=addr, password_hash=hash_password("Demo@1234"), role="seller", is_verified=True)
            db.session.add(su)
            db.session.flush()
            db.session.add(NotificationPreference(user_id=su.id))
            db.session.add(SellerProfile(
                user_id=su.id, store_name=stname,
                store_description=f"Demonstration merchant storefront in {city} for OEM-spec oils, tyres, batteries, filters & EV accessories.",
                store_address=addr, city=city, state=state, pincode=pin, lat=lat, lng=lng,
                business_phone=phone, business_email=email, gst_number=gst,
                delivery_available=deliv, pickup_available=pick,
                verification_status="verified", is_demo=True,
            ))
        else:
            sp = SellerProfile.query.filter_by(user_id=su.id).first()
            if sp:
                sp.lat, sp.lng, sp.is_demo = lat, lng, True
        seller_users.append(su)
    s1 = seller_users[0]

    # Demo Vehicle for Aarav
    if cust and not Vehicle.query.filter_by(user_id=cust.id, reg_number="TS09EX4512").first():
        v = Vehicle(
            user_id=cust.id, owner_name=cust.name, owner_phone=cust.phone, owner_email=cust.email,
            billing_address=cust.address, reg_number="TS09EX4512", brand="Maruti Suzuki", model="Swift",
            variant="VXI", mfg_year=2021, reg_year=2021, color="Metallic Silky Silver", fuel_type="petrol",
            transmission_type="manual", engine_cc=1197, current_odometer=32400, driving_frequency="moderate",
            purchase_date="2021-04-12", last_service_date="2026-02-10", last_service_odometer=24000,
            insurance_provider="HDFC ERGO Motor", insurance_policy_no="HE-9920183",
            insurance_expiry=(datetime.now(timezone.utc).date() + timedelta(days=25)).isoformat(),
            puc_number="TS-PUC-88421", puc_expiry=(datetime.now(timezone.utc).date() + timedelta(days=12)).isoformat(),
            preferred_garage_id=created_garages[0].id if created_garages else None,
            is_primary=True,
        )
        db.session.add(v)

    # Demo Spare Parts with Real Vehicle-Part Compatibility Rules
    cat_map = {c.slug: c for c in ProductCategory.query.all()}
    parts_seed = [
        ("Castrol EDGE 5W-30 Full Synthetic Engine Oil (3.5L)", "engine-oils-lubricants", "Castrol", "CAS-5W30-35L", "SKU-EO-101", 2150, 2650, 18, 0, 25, True, "Universal", None, None, None, None, "verified_compatible", "API SP / ACEA C3 for modern petrol engines"),
        ("Bosch Oil Filter – Maruti K-Series Petrol", "oil-filters", "Bosch", "0986AF0254", "SKU-OF-102", 240, 320, 18, 6, 60, True, "Maruti Suzuki", "Swift", "VXI", 2018, 2026, "verified_compatible", "Verified OEM-spec fitment for K12M/K12N petrol"),
        ("Mann-Filter Engine Air Filter – Swift / Baleno", "air-filters", "Mann-Filter", "C24024", "SKU-AF-103", 420, 550, 18, 6, 40, True, "Maruti Suzuki", "Swift", None, 2018, 2026, "verified_compatible", "Fits Swift & Baleno 1.2L Petrol"),
        ("Brembo Front Brake Pad Set – Swift / Baleno", "brake-pads", "Brembo", "P79025", "SKU-BP-104", 1950, 2400, 28, 12, 18, True, "Maruti Suzuki", "Swift", None, 2017, 2026, "verified_compatible", "Low-dust ceramic-metallic front pads"),
        ("TVS Girling Ventilated Front Brake Disc (Pair)", "brake-discs", "TVS Girling", "TVS-BD-402", "SKU-BD-105", 3200, 3800, 28, 12, 12, True, "Hyundai", "i20", None, 2016, 2025, "verified_compatible", "256mm ventilated front rotor pair"),
        ("Amaron FLO DIN44 / 45Ah Maintenance-Free Battery", "batteries", "Amaron", "AMR-DIN44", "SKU-BAT-106", 4650, 5400, 28, 36, 15, True, "Maruti Suzuki", "Swift", None, 2015, 2026, "verified_compatible", "36-month warranty; petrol hatchbacks"),
        ("Exide Matrix 65Ah Diesel SUV Battery", "batteries", "Exide", "EXD-MTX65", "SKU-BAT-107", 6200, 7100, 28, 36, 9, True, "Hyundai", "Creta", "SX Diesel", 2018, 2026, "verified_compatible", "High-cranking diesel SUV battery"),
        ("MRF ZVTV 185/65 R15 Tubeless Tyre", "tyres", "MRF", "MRF-185-65-15", "SKU-TY-108", 4850, 5500, 28, 24, 20, True, "Maruti Suzuki", "Swift", "VXI", 2018, 2026, "verified_compatible", "OEM tyre size for Swift VXI/ZXI"),
        ("Monroe OESpectrum Front Shock Absorber", "suspension-components", "Monroe", "MON-74211", "SKU-SU-109", 2850, 3400, 28, 12, 14, True, "Tata", "Nexon", None, 2017, 2026, "verified_compatible", "Gas-charged front strut"),
        ("Valeo Clutch Plate & Pressure Plate Kit", "clutch-components", "Valeo", "VAL-828412", "SKU-CL-110", 4350, 5200, 28, 12, 10, True, "Maruti Suzuki", "Swift", None, 2018, 2025, "requires_confirmation", "Verify flywheel tooth count for AMT variants"),
        ("Bosch Aerotwin Frameless Wiper Blade Set (21+16 in)", "wiper-blades", "Bosch", "3397007540", "SKU-WB-111", 790, 999, 18, 6, 45, True, "Universal", None, None, None, None, "verified_compatible", "Fits U-hook wiper arms on most sedans/hatchbacks"),
        ("Philips X-tremeVision Pro150 H4 Headlight Bulb Pair", "headlights", "Philips", "12342XVPS2", "SKU-HL-112", 1650, 1999, 28, 12, 30, True, "Universal", None, None, None, None, "verified_compatible", "12V 60/55W H4 halogen upgrade"),
        ("3M Car Care Interior & Exterior Detail Kit", "car-cleaning-products", "3M", "3M-KIT-05", "SKU-CC-113", 1150, 1499, 18, 0, 35, False, "Universal", None, None, None, None, "verified_compatible", "Shampoo, liquid wax, dashboard dresser & microfibre"),
        ("Behr Hella Engine Coolant Premix (5L)", "cooling-system-components", "Hella", "8MP376800", "SKU-CO-114", 980, 1250, 28, 0, 28, True, "Universal", None, None, None, None, "verified_compatible", "OAT long-life anti-freeze & anti-corrosion coolant"),
    ]
    extra_demo_variants = [
        ("Shell Helix Ultra 5W-40 Fully Synthetic (4L)", "engine-oils-lubricants", "Shell", "SHL-5W40-4L", "SKU-EO-115", 2850, 3400, 18, 0, 22, True, "Universal", None, None, None, None, "verified_compatible", "PurePlus technology for turbo petrol & diesel"),
        ("Mobil 1 0W-40 Advanced Full Synthetic (4L)", "engine-oils-lubricants", "Mobil", "MOB-0W40-4L", "SKU-EO-116", 3450, 4100, 18, 0, 18, True, "Universal", None, None, None, None, "verified_compatible", "High-performance synthetic oil"),
        ("Motul 8100 X-cess 5W-40 Engine Oil (5L)", "engine-oils-lubricants", "Motul", "MTL-8100-5L", "SKU-EO-117", 3950, 4600, 18, 0, 15, True, "Universal", None, None, None, None, "verified_compatible", "100% synthetic ACEA A3/B4 lubricant"),
        ("Gulf Formula GX 5W-30 Engine Oil (3.5L)", "engine-oils-lubricants", "Gulf", "GLF-5W30-35", "SKU-EO-118", 1890, 2300, 18, 0, 30, True, "Universal", None, None, None, None, "verified_compatible", "Fuel-economy synthetic formulation"),
        ("Apollo Alnac 4G 195/55 R16 Tubeless Tyre", "tyres", "Apollo", "APL-195-55-16", "SKU-TY-119", 5650, 6400, 28, 36, 16, True, "Hyundai", "i20", "Sportz", 2018, 2026, "verified_compatible", "OEM-spec touring tyre for i20 Sportz/Asta"),
        ("CEAT SecuraDrive 185/65 R15 Tubeless Tyre", "tyres", "CEAT", "CEAT-185-65-15", "SKU-TY-120", 4590, 5200, 28, 36, 20, True, "Maruti Suzuki", "Baleno", None, 2017, 2026, "verified_compatible", "Low-noise highway comfort tyre"),
        ("Michelin Primacy 4ST 205/60 R16 Tyre", "tyres", "Michelin", "MCH-205-60-16", "SKU-TY-121", 8900, 9900, 28, 60, 10, True, "Tata", "Nexon", None, 2018, 2026, "verified_compatible", "Wet-braking performance SUV tyre"),
        ("Bridgestone Turanza T005 215/60 R17 Tyre", "tyres", "Bridgestone", "BRG-215-60-17", "SKU-TY-122", 9400, 10500, 28, 60, 12, True, "Hyundai", "Creta", None, 2020, 2026, "verified_compatible", "Premium SUV highway tyre"),
        ("MRF Wanderer Street 215/65 R16 Tyre", "tyres", "MRF", "MRF-215-65-16", "SKU-TY-123", 6850, 7600, 28, 36, 14, True, "Mahindra", "XUV700", None, 2021, 2026, "verified_compatible", "Reinforced sidewall SUV tyre"),
        ("Exide Mileage ISS MRED40L Car Battery", "batteries", "Exide", "EXD-MRED40", "SKU-BAT-124", 4450, 5100, 28, 48, 16, True, "Honda", "City", None, 2016, 2026, "verified_compatible", "48-month warranty"),
        ("Amaron PRO 55B24LS Maintenance-Free Battery", "batteries", "Amaron", "AMR-55B24LS", "SKU-BAT-125", 5250, 5950, 28, 60, 14, True, "Hyundai", "i20", None, 2015, 2026, "verified_compatible", "60-month warranty"),
        ("Bosch S4 60Ah Silver Alloy Battery", "batteries", "Bosch", "BSH-S4-60AH", "SKU-BAT-126", 5900, 6700, 28, 36, 11, True, "Tata", "Nexon", None, 2018, 2026, "verified_compatible", "High-reserve capacity"),
    ]
    parts_seed.extend(extra_demo_variants)
    # Generate additional realistic SKU variants across all remaining categories to reach 60+ demo catalog items
    cat_templates = [
        ("engine-components", "Bosch", "Timing Belt & Tensioner Kit", 28, 12, 3150, 3800),
        ("fuel-filters", "Mann-Filter", "Inline High-Pressure Fuel Filter", 18, 6, 680, 890),
        ("brake-pads", "Bosch", "QuietCast Ceramic Rear Brake Pads", 28, 12, 1650, 2100),
        ("brake-discs", "Brembo", "UV-Coated Front Brake Rotor", 28, 12, 3650, 4300),
        ("wheels", "Uno Minda", "15-Inch Machined Alloy Wheel", 28, 12, 5400, 6500),
        ("suspension-components", "Monroe", "Rear Gas Shock Absorber Pair", 28, 12, 3250, 3900),
        ("clutch-components", "LuK", "RepSet Pro Clutch Assembly", 28, 12, 4850, 5800),
        ("transmission-components", "Motul", "ATF VI Automatic Transmission Fluid (2L)", 28, 0, 1750, 2150),
        ("radiators", "Behr Hella", "Aluminium Brazed Radiator Core", 28, 12, 4950, 5900),
        ("headlights", "Osram", "Night Breaker Laser H7 Headlight Pair", 28, 12, 1850, 2250),
        ("tail-lights", "Lumax", "LED Tail Lamp Assembly (RH)", 28, 6, 2650, 3200),
        ("electrical-components", "Bosch", "12V 90A Alternator Regulator", 18, 12, 2250, 2750),
        ("wiper-blades", "3M", "Silicone Flat Wiper Blade Pair (24+16 in)", 18, 6, 920, 1190),
        ("car-accessories", "3M", "Magnetic Sunshade 4-Window Set", 18, 0, 1250, 1590),
        ("interior-accessories", "AutoFurnish", "7D Custom-Fit Car Floor Mat Set", 18, 6, 2450, 3100),
        ("exterior-accessories", "3M", "Door Edge & Bumper Guard Kit", 18, 0, 650, 890),
        ("car-cleaning-products", "Meguiar's", "Ultimate Wash & Wax Car Shampoo (1.4L)", 18, 0, 1390, 1690),
    ]
    vehicle_targets = [
        ("Maruti Suzuki", "Swift", 2018, 2026),
        ("Hyundai", "i20", 2017, 2026),
        ("Tata", "Nexon", 2018, 2026),
    ]
    idx = 200
    for cslug, brand, base_name, gst, warr, sp, mrp in cat_templates:
        for vbrand, vmodel, yf, yt in vehicle_targets:
            idx += 1
            parts_seed.append((
                f"{brand} {base_name} – {vbrand} {vmodel}",
                cslug, brand, f"{brand[:3].upper()}-{idx}", f"SKU-DM-{idx}",
                sp + (idx % 3) * 150, mrp + (idx % 3) * 180, gst, warr, 15 + (idx % 20),
                True, vbrand, vmodel, None, yf, yt, "verified_compatible",
                f"Demonstration catalog variant for {vbrand} {vmodel}",
            ))
    # Add EV & Shop-distributed products so we have 120+ realistic demo products across all 8 demo shops
    ev_templates = [
        ("ev-accessories", "Exide", "Type-2 Portable EV Charging Cable (7.4 kW)", 18, 24, 11500, 13900),
        ("ev-accessories", "Bosch", "12V Auxiliary AGM Battery for EVs", 28, 36, 4950, 5800),
        ("tyres", "Michelin", "e.Primacy Low Rolling Resistance EV Tyre", 28, 60, 10200, 11800),
    ]
    for cslug, brand, base_name, gst, warr, sp, mrp in ev_templates:
        idx += 1
        parts_seed.append((
            f"{brand} {base_name}", cslug, brand, f"EV-{idx}", f"SKU-EV-{idx}",
            sp, mrp, gst, warr, 12, True, "Tata Motors", "Nexon EV", None, 2020, 2026,
            "verified_compatible", "EV-compatible component (no ICE fluids)",
        ))

    for extra_i in range(60):
        idx += 1
        shop_base = cat_templates[extra_i % len(cat_templates)]
        cslug, brand, base_name, gst, warr, sp, mrp = shop_base
        vbrand, vmodel, yf, yt = vehicle_targets[extra_i % len(vehicle_targets)]
        parts_seed.append((
            f"{brand} {base_name} Pro-Spec ({vmodel} #{idx})",
            cslug, brand, f"OEM-{idx}", f"SKU-SHP-{idx}",
            sp + (extra_i % 5) * 120, mrp + (extra_i % 5) * 150, gst, warr, 10 + (extra_i % 25),
            True, vbrand, vmodel, None, yf, yt, "verified_compatible",
            f"Demonstration SKU #{idx} for {vbrand} {vmodel}",
        ))

    for p_idx, (pname, cslug, brand, oem, sku, sp, mrp, gst, warr, stock, oem_v, cbrand, cmodel, cvar, yf, yt, cstat, cnotes) in enumerate(parts_seed):
        if Product.query.filter_by(sku=sku).first():
            continue
        cat = cat_map.get(cslug)
        assigned_seller = seller_users[p_idx % len(seller_users)]
        prod = Product(
            seller_id=assigned_seller.id, category_id=cat.id if cat else None,
            name=pname, slug=slugify(pname), brand=brand, oem_part_number=oem, sku=sku,
            description=f"{brand} {pname}. {cnotes}.",
            selling_price=Decimal(str(sp)), mrp=Decimal(str(mrp)), gst_rate=Decimal(str(gst)),
            warranty_months=warr, return_days=7, delivery_days_est=3, is_oem_verified=oem_v,
            stock_quantity=stock, low_stock_threshold=10, rating_avg=4.6, review_count=4, is_demo=True,
        )
        db.session.add(prod)
        db.session.flush()
        db.session.add(VehiclePartCompatibility(
            product_id=prod.id, brand=cbrand, model=cmodel, variant=cvar,
            year_from=yf, year_to=yt, oem_part_number=oem,
            compatibility_status=cstat, notes=cnotes,
        ))

    if Review.query.count() == 0 and created_garages:
        db.session.add(Review(
            user_id=cust.id, target_type="garage", target_id=created_garages[0].id,
            rating=5, title="Transparent quotation & timely delivery",
            comment="Job card inspection photos and itemised quotation made approval super clear.",
            is_verified_purchase=True,
        ))

    db.session.commit()


if __name__ == "__main__":
    import argparse
    from app import create_app

    parser = argparse.ArgumentParser(description="Initialize AutoCare Express DB")
    parser.add_argument("--demo", action="store_true", help="Seed optional demonstration records")
    args = parser.parse_args()

    app = create_app("development")
    with app.app_context():
        db.create_all()
        seed_reference_catalogs()
        orig = os.path.join(os.path.dirname(os.path.dirname(__file__)), "database.db.orig.bak")
        migrate_legacy_sqlite(orig)
        if args.demo:
            seed_demo_data()
            print("Database initialized with reference catalogs + demo dataset.")
        else:
            print("Database initialized with reference catalogs.")
