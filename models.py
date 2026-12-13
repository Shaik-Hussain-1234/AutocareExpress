import sqlite3
import os
import bcrypt

DB_PATH = os.getenv("DATABASE_URL", "sqlite:///database.db").replace("sqlite:///", "")

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()

    c.executescript("""
    -- ─── Users ───────────────────────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        phone TEXT,
        address TEXT,
        password TEXT NOT NULL,
        role TEXT DEFAULT 'user',
        is_verified INTEGER DEFAULT 0,
        otp TEXT,
        otp_expiry TEXT,
        created_at TEXT DEFAULT (datetime('now')),
        updated_at TEXT DEFAULT (datetime('now'))
    );

    -- ─── Password Reset Tokens ────────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS password_reset_tokens (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        token TEXT NOT NULL UNIQUE,
        expiry TEXT NOT NULL,
        used INTEGER DEFAULT 0,
        created_at TEXT DEFAULT (datetime('now')),
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    -- ─── Services ─────────────────────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS services (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        description TEXT,
        price REAL NOT NULL,
        duration_mins INTEGER DEFAULT 60,
        category TEXT DEFAULT 'general',
        icon TEXT DEFAULT 'fa-wrench'
    );

    -- ─── Service Centers ──────────────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS service_centers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        address TEXT NOT NULL,
        city TEXT,
        phone TEXT,
        email TEXT,
        lat REAL,
        lng REAL,
        working_hours TEXT DEFAULT 'Mon-Sat 8AM-8PM',
        rating REAL DEFAULT 4.0,
        is_active INTEGER DEFAULT 1,
        created_at TEXT DEFAULT (datetime('now'))
    );

    -- ─── Vehicles ─────────────────────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS vehicles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        brand TEXT NOT NULL,
        model TEXT NOT NULL,
        year INTEGER NOT NULL,
        reg_number TEXT NOT NULL,
        fuel_type TEXT DEFAULT 'petrol',
        color TEXT,
        current_odometer INTEGER DEFAULT 0,
        purchase_date TEXT,
        last_service_date TEXT,
        last_service_odometer INTEGER DEFAULT 0,
        is_active INTEGER DEFAULT 1,
        created_at TEXT DEFAULT (datetime('now')),
        updated_at TEXT DEFAULT (datetime('now')),
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    -- ─── Maintenance Rules ────────────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS maintenance_rules (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        component TEXT NOT NULL,
        display_name TEXT NOT NULL,
        interval_km INTEGER,
        interval_days INTEGER,
        description TEXT,
        icon TEXT DEFAULT 'fa-wrench',
        estimated_cost_min REAL DEFAULT 0,
        estimated_cost_max REAL DEFAULT 0
    );

    -- ─── Maintenance Records (Service History) ────────────────────────────────
    CREATE TABLE IF NOT EXISTS maintenance_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        vehicle_id INTEGER NOT NULL,
        component TEXT NOT NULL,
        service_date TEXT NOT NULL,
        odometer_at_service INTEGER DEFAULT 0,
        cost REAL DEFAULT 0,
        notes TEXT,
        service_center_id INTEGER,
        created_at TEXT DEFAULT (datetime('now')),
        FOREIGN KEY(vehicle_id) REFERENCES vehicles(id) ON DELETE CASCADE,
        FOREIGN KEY(service_center_id) REFERENCES service_centers(id)
    );

    -- ─── Bookings ─────────────────────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS bookings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        service_id INTEGER NOT NULL,
        vehicle_id INTEGER,
        service_center_id INTEGER,
        tracking_code TEXT NOT NULL UNIQUE,
        vehicle_number TEXT,
        mileage INTEGER DEFAULT 0,
        status TEXT DEFAULT 'Pending',
        notes TEXT,
        scheduled_date TEXT,
        time_slot TEXT,
        estimated_completion TEXT,
        created_at TEXT DEFAULT (datetime('now')),
        updated_at TEXT DEFAULT (datetime('now')),
        FOREIGN KEY(user_id) REFERENCES users(id),
        FOREIGN KEY(service_id) REFERENCES services(id),
        FOREIGN KEY(vehicle_id) REFERENCES vehicles(id),
        FOREIGN KEY(service_center_id) REFERENCES service_centers(id)
    );

    -- ─── Booking Status History ───────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS booking_status_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        booking_id INTEGER NOT NULL,
        status TEXT NOT NULL,
        notes TEXT,
        updated_by INTEGER,
        updated_at TEXT DEFAULT (datetime('now')),
        FOREIGN KEY(booking_id) REFERENCES bookings(id)
    );

    -- ─── Parts ────────────────────────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS parts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        description TEXT,
        brand TEXT,
        sku TEXT,
        price REAL NOT NULL,
        stock INTEGER DEFAULT 0,
        category TEXT DEFAULT 'general',
        compatibility TEXT,
        image_path TEXT,
        created_at TEXT DEFAULT (datetime('now'))
    );

    -- ─── Cart ─────────────────────────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS cart (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        part_id INTEGER NOT NULL,
        quantity INTEGER DEFAULT 1,
        added_at TEXT DEFAULT (datetime('now')),
        FOREIGN KEY(user_id) REFERENCES users(id),
        FOREIGN KEY(part_id) REFERENCES parts(id)
    );

    -- ─── Orders ───────────────────────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        total_amount REAL NOT NULL,
        payment_method TEXT DEFAULT 'card',
        payment_status TEXT DEFAULT 'Pending',
        order_status TEXT DEFAULT 'Pending',
        transaction_id TEXT,
        delivery_address TEXT,
        created_at TEXT DEFAULT (datetime('now')),
        FOREIGN KEY(user_id) REFERENCES users(id)
    );

    -- ─── Order Items ──────────────────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS order_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL,
        part_id INTEGER NOT NULL,
        quantity INTEGER NOT NULL,
        unit_price REAL NOT NULL,
        FOREIGN KEY(order_id) REFERENCES orders(id),
        FOREIGN KEY(part_id) REFERENCES parts(id)
    );

    -- ─── Reviews ──────────────────────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        booking_id INTEGER,
        service_center_id INTEGER,
        rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
        comment TEXT,
        created_at TEXT DEFAULT (datetime('now')),
        FOREIGN KEY(user_id) REFERENCES users(id),
        FOREIGN KEY(booking_id) REFERENCES bookings(id)
    );

    -- ─── Notifications ────────────────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        message TEXT NOT NULL,
        type TEXT DEFAULT 'info',
        channel TEXT DEFAULT 'in_app',
        is_read INTEGER DEFAULT 0,
        created_at TEXT DEFAULT (datetime('now')),
        FOREIGN KEY(user_id) REFERENCES users(id)
    );

    -- ─── Notification Preferences ─────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS notification_preferences (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL UNIQUE,
        email_enabled INTEGER DEFAULT 1,
        sms_enabled INTEGER DEFAULT 0,
        maintenance_alerts INTEGER DEFAULT 1,
        booking_updates INTEGER DEFAULT 1,
        promotional INTEGER DEFAULT 0,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    );

    -- ─── Damage Reports ───────────────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS damage_reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        vehicle_id INTEGER,
        image_path TEXT NOT NULL,
        analysis_result TEXT,
        overall_severity TEXT DEFAULT 'None',
        health_impact INTEGER DEFAULT 0,
        estimated_cost_min REAL DEFAULT 0,
        estimated_cost_max REAL DEFAULT 0,
        is_analyzed INTEGER DEFAULT 0,
        created_at TEXT DEFAULT (datetime('now')),
        FOREIGN KEY(user_id) REFERENCES users(id),
        FOREIGN KEY(vehicle_id) REFERENCES vehicles(id)
    );

    -- ─── Chatbot Logs ─────────────────────────────────────────────────────────
    CREATE TABLE IF NOT EXISTS chatbot_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        message TEXT NOT NULL,
        response TEXT NOT NULL,
        created_at TEXT DEFAULT (datetime('now'))
    );

    -- ─── Indexes ─────────────────────────────────────────────────────────────
    CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
    CREATE INDEX IF NOT EXISTS idx_bookings_tracking ON bookings(tracking_code);
    CREATE INDEX IF NOT EXISTS idx_bookings_user ON bookings(user_id);
    CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);
    CREATE INDEX IF NOT EXISTS idx_cart_user ON cart(user_id);
    CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id);
    CREATE INDEX IF NOT EXISTS idx_vehicles_user ON vehicles(user_id);
    CREATE INDEX IF NOT EXISTS idx_maintenance_vehicle ON maintenance_records(vehicle_id);
    CREATE INDEX IF NOT EXISTS idx_damage_user ON damage_reports(user_id);
    """)

    # ── Schema migrations (safe ALTER TABLE) ──────────────────────────────────
    for migration in [
        "ALTER TABLE users ADD COLUMN address TEXT",
        "ALTER TABLE users ADD COLUMN updated_at TEXT DEFAULT (datetime('now'))",
        "ALTER TABLE parts ADD COLUMN brand TEXT",
        "ALTER TABLE parts ADD COLUMN sku TEXT",
        "ALTER TABLE parts ADD COLUMN compatibility TEXT",
        "ALTER TABLE bookings ADD COLUMN vehicle_id INTEGER",
        "ALTER TABLE bookings ADD COLUMN service_center_id INTEGER",
        "ALTER TABLE bookings ADD COLUMN time_slot TEXT",
        "ALTER TABLE bookings ADD COLUMN updated_at TEXT DEFAULT (datetime('now'))",
        "ALTER TABLE services ADD COLUMN icon TEXT DEFAULT 'fa-wrench'",
    ]:
        try:
            c.execute(migration)
        except Exception:
            pass  # Column already exists

    # ── Seed admin user ───────────────────────────────────────────────────────
    c.execute("SELECT id FROM users WHERE email='admin@autocare.com'")
    if not c.fetchone():
        hashed = bcrypt.hashpw(b"Admin@1234", bcrypt.gensalt()).decode()
        c.execute("""INSERT INTO users (name, email, password, role, is_verified)
                     VALUES (?, ?, ?, 'admin', 1)""", ("Admin", "admin@autocare.com", hashed))

    # ── Seed services ─────────────────────────────────────────────────────────
    c.execute("SELECT COUNT(*) FROM services")
    if c.fetchone()[0] == 0:
        services = [
            ("Oil Change", "Full synthetic oil change with filter replacement", 799, 45, "maintenance", "fa-oil-can"),
            ("Tyre Rotation", "Balance and rotate all four tyres for even wear", 599, 30, "tyres", "fa-circle-notch"),
            ("Brake Inspection", "Complete brake system check including pads and fluid", 499, 60, "brakes", "fa-compact-disc"),
            ("Engine Tune-up", "Spark plugs, filters and full engine diagnostic", 2499, 120, "engine", "fa-cog"),
            ("AC Service", "Refrigerant top-up and full AC system inspection", 1499, 90, "ac", "fa-snowflake"),
            ("Full Service", "Comprehensive vehicle inspection and service package", 4999, 180, "full", "fa-tools"),
            ("Battery Replacement", "Battery load test and replacement if needed", 1999, 30, "electrical", "fa-car-battery"),
            ("Wheel Alignment", "Computerized laser wheel alignment service", 899, 45, "tyres", "fa-crosshairs"),
            ("Denting & Painting", "Minor dent removal and touch-up paint work", 3500, 240, "bodywork", "fa-paint-brush"),
            ("Car Wash & Detailing", "Full exterior wash, wax and interior detailing", 1200, 90, "detailing", "fa-tint"),
            ("Emergency Roadside", "24/7 roadside assistance and towing service", 999, 60, "emergency", "fa-truck"),
            ("Transmission Service", "Transmission oil change and system inspection", 2200, 120, "transmission", "fa-sliders-h"),
        ]
        c.executemany("""INSERT INTO services (name, description, price, duration_mins, category, icon)
                         VALUES (?,?,?,?,?,?)""", services)

    # ── Seed service centers ───────────────────────────────────────────────────
    c.execute("SELECT COUNT(*) FROM service_centers")
    if c.fetchone()[0] == 0:
        centers = [
            ("AutoCare Express – Hyderabad Central", "12 Banjara Hills Road, Hyderabad", "Hyderabad", "+91-40-1234-5678", "hyd@autocare.in", 17.4126, 78.4772, "Mon-Sat 8AM-8PM, Sun 9AM-5PM", 4.8),
            ("AutoCare Express – Bangalore Koramangala", "45 80 Feet Road, Koramangala, Bangalore", "Bangalore", "+91-80-1234-5678", "blr@autocare.in", 12.9352, 77.6245, "Mon-Sat 8AM-8PM, Sun 9AM-5PM", 4.7),
            ("AutoCare Express – Chennai Anna Nagar", "78 Anna Nagar East, Chennai", "Chennai", "+91-44-1234-5678", "chn@autocare.in", 13.0850, 80.2101, "Mon-Sat 8AM-8PM", 4.6),
            ("AutoCare Express – Mumbai Andheri", "33 Andheri West, Mumbai", "Mumbai", "+91-22-1234-5678", "mum@autocare.in", 19.1136, 72.8697, "Mon-Sat 8AM-9PM, Sun 9AM-6PM", 4.5),
            ("AutoCare Express – Pune Hinjewadi", "56 Hinjewadi Phase 1, Pune", "Pune", "+91-20-1234-5678", "pun@autocare.in", 18.5912, 73.7389, "Mon-Sat 8AM-8PM", 4.7),
        ]
        c.executemany("""INSERT INTO service_centers (name, address, city, phone, email, lat, lng, working_hours, rating)
                         VALUES (?,?,?,?,?,?,?,?,?)""", centers)

    # ── Seed maintenance rules ─────────────────────────────────────────────────
    c.execute("SELECT COUNT(*) FROM maintenance_rules")
    if c.fetchone()[0] == 0:
        rules = [
            ("engine_oil", "Engine Oil", 10000, 365, "Replace engine oil and oil filter as per manufacturer spec", "fa-oil-can", 500, 1200),
            ("oil_filter", "Oil Filter", 10000, 365, "Replace oil filter with every oil change", "fa-filter", 150, 400),
            ("air_filter", "Air Filter", 15000, 365, "Engine air filter replacement for optimal performance", "fa-wind", 200, 600),
            ("brake_pads", "Brake Pads", 40000, 730, "Inspect and replace brake pads when worn below 3mm", "fa-compact-disc", 1500, 4000),
            ("brake_fluid", "Brake Fluid", 20000, 730, "Replace brake fluid to maintain hydraulic performance", "fa-tint", 300, 700),
            ("coolant", "Engine Coolant", 40000, 730, "Flush and replace coolant to prevent overheating", "fa-thermometer-half", 400, 900),
            ("battery", "Car Battery", None, 1095, "Battery replacement or reconditioning every 2-3 years", "fa-car-battery", 1500, 4500),
            ("tyres", "Tyres", 40000, 1460, "Inspect tread depth; replace when below 1.6mm or 4 years old", "fa-circle-notch", 3000, 12000),
            ("spark_plugs", "Spark Plugs", 30000, 730, "Replace spark plugs for fuel efficiency and engine performance", "fa-bolt", 800, 2000),
            ("transmission_oil", "Transmission Oil", 50000, 1095, "Replace automatic/manual transmission fluid", "fa-sliders-h", 1000, 2500),
            ("ac_filter", "AC Cabin Filter", 15000, 365, "Replace AC cabin filter for air quality and cooling efficiency", "fa-snowflake", 300, 800),
            ("timing_belt", "Timing Belt", 80000, 1825, "Critical replacement — engine damage possible if ignored", "fa-sync", 3000, 8000),
        ]
        c.executemany("""INSERT INTO maintenance_rules (component, display_name, interval_km, interval_days, description, icon, estimated_cost_min, estimated_cost_max)
                         VALUES (?,?,?,?,?,?,?,?)""", rules)

    # ── Seed parts ────────────────────────────────────────────────────────────
    c.execute("SELECT COUNT(*) FROM parts")
    if c.fetchone()[0] == 0:
        parts = [
            ("Engine Oil 5W-30 (1L)", "Premium full synthetic motor oil for petrol engines", "Castrol", "EO-5W30-1L", 450, 50, "oil", "All petrol cars", ""),
            ("Engine Oil 10W-40 (1L)", "Semi-synthetic oil for high mileage engines", "Mobil", "EO-10W40-1L", 380, 40, "oil", "All petrol/diesel cars", ""),
            ("Oil Filter – Universal", "High-flow oil filter with anti-drain-back valve", "Bosch", "OF-UNIV-001", 180, 100, "filter", "Most Indian cars", ""),
            ("Air Filter – Maruti", "OEM-spec engine air filter for Maruti Suzuki models", "K&N", "AF-MRZ-001", 280, 80, "filter", "Swift, Baleno, Brezza", ""),
            ("AC Cabin Filter", "HEPA-grade cabin air filter removes 99% particles", "Bosch", "CF-CABIN-001", 350, 60, "filter", "Universal", ""),
            ("Spark Plug Set (4pc)", "Iridium tipped spark plugs for performance", "NGK", "SP-IRI-4PC", 1200, 40, "ignition", "4-cylinder petrol engines", ""),
            ("Brake Pads – Front (Pair)", "Semi-metallic front brake pads with wear indicator", "Brembo", "BP-FRONT-001", 1800, 30, "brakes", "Most sedans and hatchbacks", ""),
            ("Brake Pads – Rear (Pair)", "Organic rear brake pads, smooth and quiet", "Brembo", "BP-REAR-001", 1600, 25, "brakes", "Most sedans and SUVs", ""),
            ("Brake Fluid DOT 4 (500ml)", "High-performance DOT 4 brake fluid", "ATE", "BF-DOT4-500", 280, 90, "brakes", "All vehicles", ""),
            ("Wiper Blades – Pair", "All-season frameless wiper blades", "Bosch", "WB-FRAME-PR", 600, 45, "exterior", "Universal 24+16 inch", ""),
            ("Car Battery 60Ah", "Maintenance-free 60Ah battery, 18-month warranty", "Exide", "BAT-60AH-001", 3500, 20, "electrical", "Swift, i20, Nexon, etc.", ""),
            ("Coolant Concentrate 1L", "Radiator coolant concentrate, mix with water 50:50", "Havoline", "CL-CONC-1L", 350, 70, "cooling", "All water-cooled engines", ""),
            ("Timing Belt Kit", "Complete timing belt + tensioner + idler set", "Gates", "TB-KIT-001", 4500, 15, "engine", "Diesel engines", ""),
            ("Transmission Oil 1L", "ATF-compatible synthetic transmission fluid", "Castrol", "TO-ATF-1L", 650, 35, "transmission", "Automatic transmissions", ""),
            ("Wheel Nuts (Set of 20)", "Chrome wheel nuts with anti-theft lock nut", "Febi", "WN-SET-20", 450, 50, "wheels", "14mm, most Indian cars", ""),
        ]
        c.executemany("""INSERT INTO parts (name, description, brand, sku, price, stock, category, compatibility, image_path)
                         VALUES (?,?,?,?,?,?,?,?,?)""", parts)

    conn.commit()
    conn.close()
