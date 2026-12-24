"""
Comprehensive End-to-End Test Suite for AutoCare Express.
Tests Authentication, RBAC, Zero-Admin Constraint, Workflows A/B/C/D,
AI Damage Detection, ML Maintenance, Assistant, Towing, Marketplace, Payments & PDF Invoices.
"""

import io
import os
import sys
import numpy as np
import cv2
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app import create_app
from extensions import db
from models import (
    Garage,
    Product,
    ProductCategory,
    ServiceBooking,
    ServiceCatalog,
    User,
    Vehicle,
    VehiclePartCompatibility,
)
from scripts.seed_and_migrate import seed_demo_data, seed_reference_catalogs


@pytest.fixture()
def app(tmp_path):
    os.environ["FLASK_ENV"] = "testing"
    application = create_app("testing")
    application.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{tmp_path / 'test.db'}",
        PRIVATE_STORAGE_DIR=str(tmp_path / "private"),
    )
    with application.app_context():
        db.create_all()
        seed_reference_catalogs()
        seed_demo_data()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def _register_and_login(client, name, email, phone, password, role="customer", extra=None):
    payload = {
        "name": name,
        "email": email,
        "phone": phone,
        "password": password,
        "role": role,
        **(extra or {}),
    }
    res = client.post("/api/register", json=payload)
    assert res.status_code in (200, 201), res.get_json()
    data = res.get_json()
    assert data["success"] is True
    assert "dev_otp" not in data
    # Verify direct login also works without OTP
    client.post("/api/logout")
    login_res = client.post("/api/login", json={"email": email, "password": password})
    assert login_res.status_code == 200, login_res.get_json()
    return login_res.get_json()


def test_health_and_no_admin_routes(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.get_json()["status"] == "healthy"

    # Zero-admin constraint
    assert client.get("/admin").status_code == 404
    assert client.get("/api/admin/stats").status_code == 404

    # Registration rejects admin role
    reg = client.post("/api/register", json={
        "name": "Bad Admin", "email": "bad@test.com", "phone": "9876543210",
        "password": "Password@123", "role": "admin",
    })
    assert reg.status_code == 400


def test_rbac_and_cross_user_isolation(client):
    _register_and_login(client, "Cust One", "c1@test.com", "9876500001", "Pass@1234", "customer")
    v_res = client.post("/api/vehicles", json={
        "reg_number": "TS09AB1234", "brand": "Hyundai", "model": "i20", "mfg_year": 2022, "current_odometer": 12000
    })
    assert v_res.status_code == 201
    vid = v_res.get_json()["data"]["id"]

    # Mechanic dashboard forbidden for customer
    assert client.get("/mechanic/dashboard").status_code in (302, 403)
    assert client.get("/api/mechanic/dashboard").status_code == 403
    assert client.get("/api/seller/dashboard").status_code == 403

    # Second customer cannot access first customer's vehicle
    client.post("/api/logout")
    _register_and_login(client, "Cust Two", "c2@test.com", "9876500002", "Pass@1234", "customer")
    assert client.get(f"/api/vehicles/{vid}").status_code == 404


def test_workflow_a_maintenance_booking_quotation_invoice(client, app):
    # 1. Customer registers vehicle
    _register_and_login(client, "Aarav", "aarav@test.com", "9876500010", "Pass@1234", "customer")
    v_res = client.post("/api/vehicles", json={
        "reg_number": "TS09EX4512", "brand": "Hyundai", "model": "i20",
        "variant": "Asta", "mfg_year": 2020, "fuel_type": "petrol", "current_odometer": 32000
    })
    assert v_res.status_code == 201
    vid = v_res.get_json()["data"]["id"]

    # 2. Health report & ML prediction
    h_res = client.get(f"/api/vehicles/{vid}/health")
    assert h_res.status_code == 200
    assert len(h_res.get_json()["data"]["breakdown"]) == 12

    ml_res = client.post(f"/api/vehicles/{vid}/predict-ml", json={})
    assert ml_res.status_code == 200
    assert ml_res.get_json()["success"] is True

    # 3. Book service & test slot conflict
    with app.app_context():
        svc = ServiceCatalog.query.first()
        garage = Garage.query.first()
        svc_id, gid = svc.id, garage.id
        mech_user = db.session.get(User, garage.owner_user_id)
        mech_email = mech_user.email

    b_res = client.post("/api/bookings", json={
        "vehicle_id": vid, "service_ids": [svc_id], "garage_id": gid,
        "scheduled_date": "2027-05-20", "time_slot": "09:00 AM", "service_mode": "garage_visit"
    })
    assert b_res.status_code == 201
    bid = b_res.get_json()["data"]["id"]

    # 4. Mechanic accepts, creates job card & quotation
    client.post("/api/logout")
    client.post("/api/login", json={"email": mech_email, "password": "Password@123"})
    # Seeded mechanic might use a different password; ensure login works by setting known hash in test
    with app.app_context():
        import bcrypt
        u = User.query.filter_by(email=mech_email).first()
        u.password_hash = bcrypt.hashpw(b"Mech@1234", bcrypt.gensalt()).decode()
        u.is_verified = True
        db.session.commit()
    assert client.post("/api/login", json={"email": mech_email, "password": "Mech@1234"}).status_code == 200

    assert client.post(f"/api/mechanic/bookings/{bid}/accept", json={}).status_code == 200
    jc = client.post(f"/api/mechanic/bookings/{bid}/job-card", json={
        "odometer_reading": 32050, "initial_condition": "Good", "identified_issues": "Oil dark"
    })
    assert jc.status_code in (200, 201)

    q_res = client.post(f"/api/mechanic/bookings/{bid}/quotation", json={
        "items": [{"item_type": "service", "description": "Engine Oil Change", "quantity": 1, "unit_price": 2500, "gst_rate": 18}]
    })
    assert q_res.status_code in (200, 201)
    qid = q_res.get_json()["data"]["id"]

    # 5. Customer approves quotation, pays & downloads PDF invoice
    client.post("/api/logout")
    client.post("/api/login", json={"email": "aarav@test.com", "password": "Pass@1234"})
    assert client.post(f"/api/quotations/{qid}/respond", json={"decision": "approved"}).status_code == 200

    intent = client.post("/api/payments/create-intent", json={"entity_type": "booking", "entity_id": bid, "method": "razorpay"})
    assert intent.status_code == 200
    pid = intent.get_json()["data"]["payment_id"]
    ver = client.post("/api/payments/verify", json={"payment_id": pid})
    assert ver.status_code == 200

    pdf = client.get(f"/api/bookings/{bid}/invoice")
    assert pdf.status_code == 200
    assert pdf.mimetype == "application/pdf"


def test_workflow_b_damage_detection_and_towing(client, app):
    _register_and_login(client, "Riya", "riya@test.com", "9876500020", "Pass@1234", "customer")
    v_res = client.post("/api/vehicles", json={
        "reg_number": "TS09CD9988", "brand": "Maruti", "model": "Swift", "mfg_year": 2021
    })
    vid = v_res.get_json()["data"]["id"]

    # Create synthetic car image for CV pipeline
    img = np.zeros((240, 320, 3), dtype=np.uint8)
    cv2.rectangle(img, (40, 60), (280, 180), (180, 180, 200), -1)
    _, buf = cv2.imencode(".jpg", img)

    dmg = client.post("/api/damage/analyze", data={
        "vehicle_id": str(vid),
        "images": (io.BytesIO(buf.tobytes()), "car_damage.jpg"),
    }, content_type="multipart/form-data")
    assert dmg.status_code == 200
    assert dmg.get_json()["success"] is True

    # Towing request
    prov = client.get("/api/towing/providers").get_json()["data"]
    assert len(prov) > 0
    gid = prov[0]["id"]

    tow = client.post("/api/towing/requests", json={
        "vehicle_id": vid, "emergency_type": "accident",
        "pickup_address": "Madhapur Main Road, Hyderabad", "destination_garage_id": gid
    })
    assert tow.status_code == 201
    tid = tow.get_json()["data"]["id"]

    # Mechanic accepts and completes towing
    with app.app_context():
        import bcrypt
        g = db.session.get(Garage, gid)
        u = db.session.get(User, g.owner_user_id)
        u.password_hash = bcrypt.hashpw(b"Mech@1234", bcrypt.gensalt()).decode()
        u.is_verified = True
        db.session.commit()
        m_email = u.email

    client.post("/api/logout")
    client.post("/api/login", json={"email": m_email, "password": "Mech@1234"})
    assert client.post(f"/api/mechanic/towing/{tid}/accept", json={"operator_name": "Ramesh"}).status_code == 200
    st = client.put(f"/api/mechanic/towing/{tid}/status", json={"status": "Vehicle delivered to garage"})
    assert st.status_code == 200


def test_workflow_c_marketplace_order_shipment_and_assistant(client, app):
    _register_and_login(client, "Vikram", "vikram@test.com", "9876500030", "Pass@1234", "customer")
    parts = client.get("/api/parts").get_json()["data"]
    assert len(parts) > 0
    part = parts[0]

    # Stock validation check
    over_stock = client.post("/api/cart", json={"product_id": part["id"], "quantity": 999999})
    assert over_stock.status_code == 400

    assert client.post("/api/cart", json={"product_id": part["id"], "quantity": 1}).status_code == 200
    ord_res = client.post("/api/orders", json={
        "payment_method": "razorpay",
        "shipping_address": {"name": "Vikram", "phone": "9876500030", "line1": "Hitech City", "city": "Hyderabad", "pincode": "500081"},
        "billing_address": {"name": "Vikram", "phone": "9876500030", "line1": "Hitech City", "city": "Hyderabad", "pincode": "500081"},
    })
    assert ord_res.status_code == 201
    oid = ord_res.get_json()["data"]["id"]

    intent = client.post("/api/payments/create-intent", json={"entity_type": "order", "entity_id": oid, "method": "razorpay"})
    pid = intent.get_json()["data"]["payment_id"]
    assert client.post("/api/payments/verify", json={"payment_id": pid}).status_code == 200

    pdf = client.get(f"/api/orders/{oid}/invoice")
    assert pdf.status_code == 200
    assert pdf.mimetype == "application/pdf"

    # Assistant multilingual test
    chat = client.post("/api/assistant/chat", json={"message": "My engine is overheating", "language": "en"})
    assert chat.status_code == 200
    assert len(chat.get_json()["data"]["reply"]) > 10


def test_all_pages_render_without_500(client):
    public_routes = ["/", "/login", "/register", "/otp", "/forgot-password", "/booking", "/parts", "/cart", "/tracking", "/nearby-mechanics", "/roadside", "/reviews"]
    for route in public_routes:
        r = client.get(route)
        assert r.status_code == 200, f"Public route {route} returned {r.status_code}"

    _register_and_login(client, "PageUser", "pageuser@test.com", "9876500099", "Pass@1234", "customer")
    auth_routes = ["/dashboard", "/garage", "/diagnostics", "/orders", "/account", "/payment"]
    for route in auth_routes:
        r = client.get(route)
        assert r.status_code == 200, f"Auth route {route} returned {r.status_code}"


def test_strong_password_and_location_and_catalog_scale(client, app):
    # Weak password rejected
    weak = client.post("/api/register", json={
        "name": "Weak", "email": "weak@test.com", "phone": "9876543210", "password": "password123", "role": "customer"
    })
    assert weak.status_code == 400

    # Reverse geocode endpoint responds cleanly
    geo = client.get("/api/geocode/reverse?lat=17.4126&lng=78.4482")
    assert geo.status_code == 200
    assert geo.get_json()["success"] is True

    # Location radius filter
    near = client.get("/api/garages?lat=17.4126&lng=78.4482&max_distance=15")
    assert near.status_code == 200
    assert len(near.get_json()["data"]) >= 1

    # Demo catalog has 120+ products, 8+ shops, 120+ vehicle specs across 30+ makes
    with app.app_context():
        from models import SellerProfile, VehicleSpecification, Payment
        assert Product.query.count() >= 120
        assert SellerProfile.query.count() >= 8
        assert VehicleSpecification.query.count() >= 120

    # Shop-First API & Single-Shop Cart Conflict
    shops = client.get("/api/shops").get_json()["data"]
    assert len(shops) >= 8
    s1_prods = client.get(f"/api/shops/{shops[0]['seller_id']}").get_json()["data"]["products"]
    s2_prods = client.get(f"/api/shops/{shops[1]['seller_id']}").get_json()["data"]["products"]
    assert len(s1_prods) > 0 and len(s2_prods) > 0

    _register_and_login(client, "ShopUser", "shopuser@test.com", "9876500077", "Pass@1234", "customer")
    assert client.post("/api/cart", json={"product_id": s1_prods[0]["id"], "quantity": 1}).status_code == 200
    conflict = client.post("/api/cart", json={"product_id": s2_prods[0]["id"], "quantity": 1})
    assert conflict.status_code == 409
    assert conflict.get_json()["conflict"] is True

    # EV compatibility check: EV must not get engine oil recommended as compatible
    ev_res = client.post("/api/vehicles", json={
        "reg_number": "TS09EV0001", "brand": "Tata Motors", "model": "Nexon EV",
        "mfg_year": 2024, "fuel_type": "electric", "transmission_type": "single-speed ev"
    })
    assert ev_res.status_code == 201
    ev_id = ev_res.get_json()["data"]["id"]
    oil_parts = client.get(f"/api/parts?search=Engine%20Oil&vehicle_id={ev_id}").get_json()["data"]
    assert all(p.get("compatibility_status") == "Not compatible" for p in oil_parts)

    # Forgot password reset link flow (no OTP)
    fp = client.post("/api/forgot-password", json={"email": "shopuser@test.com"}).get_json()
    assert fp["success"] is True
    tok = fp.get("dev_reset_token")
    assert tok
    rp = client.post("/api/reset-password", json={"token": tok, "new_password": "NewPass@1234", "confirm_password": "NewPass@1234"})
    assert rp.status_code == 200
    assert client.post("/api/login", json={"email": "shopuser@test.com", "password": "NewPass@1234"}).status_code == 200


def test_titanium_packages_checkout_context_and_safety_assessment(client, app):
    # Verify 4 service packages with inclusions
    svcs = client.get("/api/services").get_json()["data"]
    pkgs = [s for s in svcs if s.get("is_package")]
    assert len(pkgs) == 4
    assert all(len(p.get("inclusions") or []) >= 5 for p in pkgs)

    # Verify Langar Houz vs Uppal location distance ordering
    lh = client.get("/api/garages?lat=17.3728&lng=78.4197&max_distance=10").get_json()["data"]
    assert len(lh) >= 1
    assert "Langar Houz" in lh[0]["name"]

    up = client.get("/api/garages?lat=17.4058&lng=78.5591&max_distance=10").get_json()["data"]
    assert len(up) >= 1
    assert "Uppal" in up[0]["name"]

    # Register customer, create COD order, verify unpaid pro-forma PDF & payment context
    _register_and_login(client, "PayTest", "paytest@test.com", "9876500088", "Pass@1234", "customer")
    shops = client.get("/api/shops").get_json()["data"]
    prod = client.get(f"/api/shops/{shops[0]['seller_id']}").get_json()["data"]["products"][0]
    assert client.post("/api/cart", json={"product_id": prod["id"], "quantity": 1}).status_code == 200
    ord_res = client.post("/api/orders", json={
        "payment_method": "cod",
        "shipping_address": {"name": "PayTest", "phone": "9876500088", "line1": "Langar Houz", "city": "Hyderabad", "pincode": "500008"},
    })
    assert ord_res.status_code == 201
    oid = ord_res.get_json()["data"]["id"]

    ctx = client.get(f"/api/payments/context?entity_type=order&entity_id={oid}")
    assert ctx.status_code == 200
    assert ctx.get_json()["data"]["total_amount"] > 0

    pdf_unpaid = client.get(f"/api/orders/{oid}/invoice")
    assert pdf_unpaid.status_code == 200
    assert pdf_unpaid.mimetype == "application/pdf"
    assert len(pdf_unpaid.data) > 500

    # AI damage safety assessment RED on critical flags + PDF report
    img = np.zeros((200, 300, 3), dtype=np.uint8)
    _, buf = cv2.imencode(".jpg", img)
    dmg = client.post("/api/damage/analyze", data={
        "damaged_component": "front_collision",
        "safety_flags": "airbags,fluid_leak",
        "images": (io.BytesIO(buf.tobytes()), "front.jpg"),
    }, content_type="multipart/form-data")
    assert dmg.status_code == 200
    d_json = dmg.get_json()["data"]
    assert d_json["safety_level"] == "RED"
    assert d_json["estimated_cost_max"] > 0

    dmg_pdf = client.get(f"/api/damage/reports/{d_json['id']}/pdf")
    assert dmg_pdf.status_code == 200
    assert dmg_pdf.mimetype == "application/pdf"


def test_upgrade_password_and_private_assistant_history(client):
    assert client.get("/").status_code == 200
    as_guest = client.post("/api/assistant/chat", json={"message": "my booking"})
    assert as_guest.get_json()["data"]["source"] == "account_required"
    assert client.get("/api/assistant/history").status_code == 401
    assert client.post("/api/assistant/chat", json={"message": "x" * 1001}).status_code == 400
    for i, password in enumerate(["Ab1@x", "abcdef", "Abcdef", "Abcde1", "abc1@x", "ABC1@X"]):
        invalid = client.post("/api/register", json={"name": "Invalid", "email": f"invalid{i}@example.com", "phone": "9876500998", "password": password, "role": "customer"})
        assert invalid.status_code == 400
    _register_and_login(client, "Six Character", "six@example.com", "9876500999", "Ab1@xy")
    assert client.post("/api/assistant/chat", json={"message": "my booking"}).get_json()["data"]["source"] == "account_database"
    history = client.get("/api/assistant/history").get_json()["data"]
    assert len(history) == 1 and history[0]["message"] == "my booking"
    client.post("/api/logout")
    _register_and_login(client, "Second User", "second@example.com", "9876500997", "Cd2#xy")
    assert client.get("/api/assistant/history").get_json()["data"] == []
    assert client.delete("/api/assistant/history").status_code == 200
    assert client.get("/api/parts/nearby-offers?q=filter").status_code == 400


def test_maps_fallback_and_provider_label(client, monkeypatch):
    import routes.social as social
    def quota(*args):
        raise RuntimeError("Demo quota")
    sample = {"id": "osm_node_1", "name": "Test garage", "source": "osm",
              "open_now": None, "rating_avg": None, "distance_km": 2}
    monkeypatch.setattr(social, "nearby_places", quota)
    monkeypatch.setattr(social, "nearby_osm_places", lambda *args: [sample])
    res = client.get("/api/nearby-businesses?lat=17.4&lng=78.4&radius=10")
    assert res.status_code == 200
    payload = res.get_json()
    assert payload["source"] == "OpenStreetMap"
    assert payload["data"] == [sample]
    assert "Google Maps unavailable" in payload["notice"]
    assert client.get("/api/nearby-businesses?lat=99&lng=78.4").status_code == 400
