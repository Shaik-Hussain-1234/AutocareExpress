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
    for i, password in enumerate(["Ab1@x", "abcdef", "Abcdef", "Abcde1", "abc1@x", "ABC1@X", "Ab1@xy"]):
        invalid = client.post("/api/register", json={"name": "Invalid", "email": f"invalid{i}@example.com", "phone": "9876500998", "password": password, "role": "customer"})
        assert invalid.status_code == 400
    _register_and_login(client, "Eight Character", "eight@example.com", "9876500999", "Ab1@xyzz")
    assert client.post("/api/assistant/chat", json={"message": "my booking"}).get_json()["data"]["source"] == "account_database"
    history = client.get("/api/assistant/history").get_json()["data"]
    assert len(history) == 1 and history[0]["message"] == "my booking"
    client.post("/api/logout")
    _register_and_login(client, "Second User", "second@example.com", "9876500997", "Cd2#xyzz")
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


def test_regression_payments_diagnostics_and_private_media(client, app, monkeypatch):
    import json, hmac, hashlib
    from datetime import date, timedelta
    from models import Payment, Order, Notification, MaintenanceRule
    from services.storage_service import private_image_path
    _register_and_login(client,"Regression User","regression@example.com","9876500876","Strong@123")
    customer=User.query.filter_by(email="regression@example.com").first()
    customer_id=customer.id
    v=client.post("/api/vehicles",json={"reg_number":"TS09RR9012","brand":"Hyundai","model":"i20","mfg_year":2020,"fuel_type":"petrol","current_odometer":30000,"last_service_odometer":25000,"last_service_date":(date.today()-timedelta(days=180)).isoformat()})
    assert v.status_code==201,v.get_json()
    vid=v.get_json()["data"]["id"]
    pred=client.post(f"/api/vehicles/{vid}/predict-ml",json={})
    assert pred.get_json()["model_assessment"]["status"]=="model_inference",pred.get_json()["model_assessment"]
    assert client.get("/api/customer/dashboard").get_json()["success"]
    garage=Garage.query.filter(Garage.owner_user_id.isnot(None)).first()
    svc=ServiceCatalog.query.first()
    mechanic_id=garage.owner_user_id
    book={"vehicle_id":vid,"service_ids":[svc.id],"garage_id":garage.id,"scheduled_date":(date.today()+timedelta(days=7)).isoformat(),"time_slot":"09:00 AM","service_mode":"garage_visit"}
    r=client.post("/api/bookings",json=book)
    assert r.status_code==201,r.get_json()
    bid=r.get_json()["data"]["id"]
    assert client.post("/api/bookings",json=book).status_code==409
    assert client.get("/api/notifications").get_json()["unread_count"]>0
    assert client.post("/api/notifications/read",json={}).status_code==200
    assert client.get("/api/notifications").get_json()["unread_count"]==0
    with client.session_transaction() as sess:sess.update(user_id=mechanic_id,role="mechanic")
    assert client.post(f"/api/mechanic/bookings/{bid}/accept",json={}).status_code==200
    component=MaintenanceRule.query.first().component
    assert client.post(f"/api/mechanic/bookings/{bid}/inspect",json={"components":[{"component":component,"status":"yellow","condition":"Inspect"}]}).status_code==200
    _,img=cv2.imencode(".jpg",np.zeros((60,80,3),dtype=np.uint8))
    assert client.post(f"/api/mechanic/bookings/{bid}/photos",data={"stage":"before","photo":(io.BytesIO(img.tobytes()),"vehicle.jpg")},content_type="multipart/form-data").status_code==201
    from models import RepairPhotograph
    photo=RepairPhotograph.query.filter_by(booking_id=bid).first().image_path
    assert client.get(photo).status_code==200
    assert client.get("/api/mechanic/dashboard").get_json()["success"]
    with client.session_transaction() as sess:sess.update(user_id=customer_id,role="customer")
    assert client.get(photo).status_code==200
    with pytest.raises(ValueError):private_image_path(f"user_{customer_id}/../user_{mechanic_id}/damage/a.jpg")
    assert client.post("/api/payments/create-intent",json={"entity_type":"booking","entity_id":bid,"method":"cash","partial_amount":1}).status_code==400
    target={"entity_type":"booking","entity_id":bid,"method":"cash"}
    intent=client.post("/api/payments/create-intent",json=target)
    assert intent.status_code==200,intent.get_json()
    pid=intent.get_json()["data"]["payment_id"]
    assert client.post("/api/payments/verify",json={"payment_id":pid}).get_json()["data"]["status"]=="pending_offline"
    assert client.post(f"/api/payments/{pid}/confirm-cash",json={}).status_code==404
    with client.session_transaction() as sess:sess.update(user_id=mechanic_id,role="mechanic")
    assert client.post(f"/api/payments/{pid}/confirm-cash",json={}).status_code==409
    ServiceBooking.query.filter_by(id=bid).first().status="Final billing";db.session.commit()
    assert client.post(f"/api/payments/{pid}/confirm-cash",json={}).status_code==200
    assert db.session.get(Payment,pid).status=="paid"
    assert client.get(f"/api/bookings/{bid}/invoice").mimetype=="application/pdf"
    with client.session_transaction() as sess:sess.update(user_id=customer_id,role="customer")
    part=Product.query.filter(Product.stock_quantity>2).first(); stock=part.stock_quantity; part_id=part.id
    assert client.post("/api/cart",json={"product_id":part_id,"quantity":1}).status_code==200
    addr={"name":"Regression User","phone":"9876500876","line1":"Test Street","city":"Hyderabad","pincode":"500001"}
    assert client.post("/api/orders",json={"payment_method":"cod"}).status_code==400
    order=client.post("/api/orders",json={"payment_method":"cod","shipping_address":addr})
    assert order.status_code==201,order.get_json()
    oid=order.get_json()["data"]["id"]
    assert Payment.query.filter_by(entity_type="order",entity_id=oid,status="pending_offline").first()
    assert client.post(f"/api/orders/{oid}/cancel",json={}).status_code==200
    db.session.expire_all()
    assert db.session.get(Product,part_id).stock_quantity==stock
    assert client.post("/api/cart",json={"product_id":part_id,"quantity":1}).status_code==200
    oid=client.post("/api/orders",json={"payment_method":"card","shipping_address":addr}).get_json()["data"]["id"]
    app.config.update(RAZORPAY_KEY_ID="rzp_test_mock",RAZORPAY_KEY_SECRET="mock_secret",RAZORPAY_WEBHOOK_SECRET="mock_webhook",PAYMENT_MODE="test")
    from types import SimpleNamespace
    import razorpay
    monkeypatch.setattr(razorpay,"Client",lambda **kw:SimpleNamespace(order=SimpleNamespace(create=lambda opts:{"id":"order_mock_test"})))
    intent=client.post("/api/payments/create-intent",json={"entity_type":"order","entity_id":oid,"method":"card"})
    assert intent.status_code==200,intent.get_json()
    p=intent.get_json()["data"]
    assert p["gateway"]=="razorpay_test"
    assert client.post("/api/payments/verify",json={"payment_id":p["payment_id"],"razorpay_order_id":"order_mock_test","razorpay_payment_id":"pay_mock","razorpay_signature":"bad"}).status_code==400
    def webhook(paise, signature=True):
        payload=json.dumps({"event":"payment.captured","payload":{"payment":{"entity":{"id":"pay_mock","order_id":"order_mock_test","status":"captured","currency":"INR","amount":paise}}}}).encode()
        sig=hmac.new(b"mock_webhook",payload,hashlib.sha256).hexdigest() if signature else "bad"
        return client.post("/api/webhooks/razorpay",data=payload,headers={"X-Razorpay-Signature":sig},content_type="application/json")
    assert webhook(p["amount_paise"],False).status_code==401
    assert webhook(100).status_code==409
    assert webhook(p["amount_paise"]).status_code==200
    assert webhook(p["amount_paise"]).status_code==200
    assert db.session.get(Order,oid).payment_status=="paid"
    assert client.get(f"/api/orders/{oid}/invoice").mimetype=="application/pdf"


def test_location_discovery_towing_multilingual_and_cashfree(client, app, monkeypatch):
    import hashlib, hmac, base64, json
    import routes.social as social
    import routes.towing as towing
    import services.assistant_discovery as assistant
    import services.cashfree_service as cf
    from models import Payment, Order
    # Mock business records only; don't claim real listings or query live map providers.
    far=(18.4386,79.1288)
    gh=(17.4500,78.6800)
    sample={"id":"google_mock","name":"Mock Karimnagar workshop","address":"Mock provider result","lat":far[0],"lng":far[1],"distance_km":1.2,"phone":"9000000000","rating_avg":4.5,"rating_count":10,"source":"google","open_now":True}
    calls=[]
    def fake_resolve(area,*args,**kwargs):
        calls.append(area)
        return {"label":area,"city":area,"state":"Telangana","lat":far[0],"lng":far[1],"source":"test"}
    monkeypatch.setattr(social,"resolve_location",fake_resolve)
    monkeypatch.setattr(assistant,"resolve_location",fake_resolve)
    monkeypatch.setattr(assistant,"discover",lambda *a,**k:([sample],"Google Maps",""))
    monkeypatch.setattr(towing,"discover",lambda *a,**k:([dict(sample,name="Mock towing operator")],"Google Maps",""))
    r=client.post("/api/geocode/address",json={"address":"Karimnagar, Telangana"})
    assert r.get_json()["data"]["lat"]==far[0]
    # A small search radius should not show existing Hyderabad demo workshops as nearby.
    r=client.get(f"/api/garages?lat={far[0]}&lng={far[1]}&max_distance=10")
    assert not r.get_json()["data"]
    r=client.get(f"/api/towing/providers?lat={far[0]}&lng={far[1]}&radius=25&state=Telangana&external=true")
    d=r.get_json();assert d["data"]==[] and len(d["external"])==1
    assert {"1033","112","1073","108"}.issubset({p["number"] for p in d["helplines"]})
    r=client.get("/api/roadside/helplines?state=Andhra Pradesh")
    assert {"1033","112","108"}.issubset({p["number"] for p in r.get_json()["data"]})
    # Actual result cards in assistant, override saved location with asked location.
    r=client.post("/api/assistant/chat",json={"message":"Find service centers in Karimnagar","location":{"label":"Uppal","lat":gh[0],"lng":gh[1]},"language":"en"})
    d=r.get_json()["data"];assert d["source"]=="live_locations",d
    assert "Mock Karimnagar workshop" in d["reply"] and "9000000000" in d["reply"]
    assert calls[-1]=="Karimnagar"
    r=client.post("/api/assistant/chat",json={"message":"కరీంనగర్ లో సర్వీస్ సెంటర్లు చూపించండి","language":"en"})
    d=r.get_json()["data"];assert d["language"]=="te" and "సమీపంలో" in d["reply"] and "Mock Karimnagar workshop" in d["reply"],d
    r=client.post("/api/assistant/chat",json={"message":"సమీప గ్యారేజీలు","language":"en"})
    d=r.get_json()["data"];assert d["search_kind"]=="repair" and d["language"]=="te"
    r=client.post("/api/assistant/chat",json={"message":"Siddipet","followup":"repair","language":"te"})
    assert r.get_json()["data"]["source"]=="live_locations" and calls[-1]=="Siddipet"
    _register_and_login(client,"Cashfree Test","cashfree@example.com","9876500789","Strong@123")
    garage=Garage.query.filter_by(offers_towing=True,is_active=True).first()
    r=client.post("/api/towing/requests",json={"emergency_type":"breakdown","pickup_address":"Karimnagar","destination_garage_id":garage.id,"pickup_lat":far[0],"pickup_lng":far[1]})
    assert r.status_code==409,r.get_json()
    app.config.update(ALLOW_OFFLINE_PAYMENTS=False,PAYMENT_MODE="test",PAYMENT_GATEWAY="auto",CASHFREE_APP_ID="mock_cf",CASHFREE_SECRET_KEY="mock_secret")
    part=Product.query.filter(Product.stock_quantity>2).first()
    assert client.post("/api/cart",json={"product_id":part.id,"quantity":1}).status_code==200
    addr={"name":"Cashfree Test","phone":"9876500789","line1":"Test Street","city":"Hyderabad","pincode":"500001"}
    assert client.post("/api/orders",json={"payment_method":"cod","shipping_address":addr}).status_code==400
    r=client.post("/api/orders",json={"payment_method":"online","shipping_address":addr})
    assert r.status_code==201,r.get_json()
    oid=r.get_json()["data"]["id"]
    ctx=client.get(f"/api/payments/context?entity_type=order&entity_id={oid}").get_json()["data"]
    assert ctx["preferred_gateway"]=="cashfree" and ctx["offline_allowed"] is False
    state={"paid":False,"wrong_amount":False,"orders":{}}
    def mock_request(method,path,mode,**kwargs):
        assert mode=="test"
        if method=="POST":
            payload=kwargs["json"];ref=payload["order_id"];state["orders"][ref]=payload
            return {"order_id":ref,"payment_session_id":"mock_session"}
        ref=path.split("/")[2];amount=state["orders"][ref]["order_amount"]
        if path.endswith("/payments"):
            return [{"order_id":ref,"payment_status":"SUCCESS","payment_currency":"INR","payment_amount":1 if state["wrong_amount"] else amount,"cf_payment_id":"123456"}]
        return {"order_id":ref,"order_amount":amount,"order_currency":"INR","order_status":"PAID" if state["paid"] else "ACTIVE","payment_session_id":"mock_session"}
    monkeypatch.setattr(cf,"_request",mock_request)
    payload={"entity_type":"order","entity_id":oid,"method":"cashfree"}
    r=client.post("/api/payments/create-intent",json=payload)
    assert r.status_code==200,r.get_json()
    intent=r.get_json()["data"];pid=intent["payment_id"];assert intent["gateway"]=="cashfree_test" and intent["payment_session_id"]=="mock_session"
    assert client.post("/api/payments/create-intent",json=payload).get_json()["data"]["payment_id"]==pid
    assert client.post("/api/payments/verify",json={"payment_id":pid}).status_code==409
    state["paid"]=True;state["wrong_amount"]=True
    assert client.post("/api/payments/verify",json={"payment_id":pid}).status_code==409
    raw=json.dumps({"type":"PAYMENT_SUCCESS_WEBHOOK","data":{"order":{"order_id":intent["gateway_order_id"]}}}).encode();ts="1234567890"
    sig=base64.b64encode(hmac.new(b"mock_secret",ts.encode()+raw,hashlib.sha256).digest()).decode()
    def webhook(signature):return client.post("/api/webhooks/cashfree",data=raw,content_type="application/json",headers={"x-webhook-timestamp":ts,"x-webhook-signature":signature})
    assert webhook("bad").status_code==401
    assert webhook(sig).status_code==409
    state["wrong_amount"]=False
    assert webhook(sig).status_code==200
    assert webhook(sig).status_code==200
    assert db.session.get(Payment,pid).status=="paid" and db.session.get(Order,oid).payment_status=="paid"
    assert client.get(f"/api/orders/{oid}/invoice").mimetype=="application/pdf"


def test_loyalty_earned_once_and_redeemed_at_final_billing(client, app):
    from models import Invoice, RewardTransaction
    _register_and_login(client,"Rewards Customer","rewards@example.com","9876500678","Strong@123")
    uid=User.query.filter_by(email="rewards@example.com").first().id
    g=Garage.query.filter(Garage.owner_user_id.isnot(None)).first()
    gid,mid=g.id,g.owner_user_id
    def book(code,status="Final billing"):
        b=ServiceBooking(booking_code=code,user_id=uid,garage_id=gid,vehicle_number="TS09AB1234",scheduled_date="2027-01-02",status=status,estimated_amount=1500,final_amount=1500)
        db.session.add(b);db.session.commit()
        return b.id
    def balance():return client.get("/api/rewards").get_json()["data"]["balance"]
    def intent(bid,points=0,method="demo"):
        return client.post("/api/payments/create-intent",json={"entity_type":"booking","entity_id":bid,"method":method,"redeem_points":points})
    def pay(pid):return client.post("/api/payments/verify",json={"payment_id":pid})
    a=book("REWARD-ONE");assert balance()==0
    assert intent(a,500).status_code==400
    r=intent(a);assert r.status_code==200,r.get_json()
    pid=r.get_json()["data"]["payment_id"];assert pay(pid).status_code==200
    assert balance()==0 # Paid but not completed.
    with client.session_transaction() as sess:sess.update(user_id=mid,role="mechanic")
    assert client.put(f"/api/mechanic/bookings/{a}/status",json={"status":"Service completed"}).status_code==200
    assert client.put(f"/api/mechanic/bookings/{a}/status",json={"status":"Service completed"}).status_code==200
    with client.session_transaction() as sess:sess.update(user_id=uid,role="customer")
    assert balance()==300
    assert pay(pid).status_code==200 and balance()==300
    b=book("REWARD-TWO","Service completed")
    assert balance()==300 # Completed but unpaid.
    assert pay(intent(b).get_json()["data"]["payment_id"]).status_code==200
    assert balance()==500
    c=book("REWARD-THREE")
    assert intent(c,1000).status_code==400 and balance()==500
    assert intent(c,300).status_code==400 and balance()==500
    assert intent(c,500,"cashfree").status_code==400 and balance()==500
    r=intent(c,500);assert r.status_code==200,r.get_json()
    pd=r.get_json()["data"];assert pd["amount"]==1450 and balance()==0
    assert intent(c,500).get_json()["data"]["payment_id"]==pd["payment_id"] and balance()==0
    assert pay(pd["payment_id"]).status_code==200
    inv=Invoice.query.filter_by(entity_type="booking",entity_id=c).first()
    assert inv.discount_amount==50 and inv.total_amount==1450
    assert client.get(f"/api/bookings/{c}/invoice").mimetype=="application/pdf"
    data=client.get("/api/rewards").get_json()["data"]
    assert [(t["points"],t["discount"]) for t in data["tiers"]]==[(500,50),(1000,100),(2000,500),(3000,1000)]
    assert RewardTransaction.query.filter_by(user_id=uid).count()==3


def test_checkout_cancellation_dashboard_and_nearby_towing(client, app, monkeypatch):
    from models import Payment, RewardTransaction
    import routes.towing as towing
    _register_and_login(client,"Cancellation User","canceltest@example.com","9876500679","Strong@123")
    uid=User.query.filter_by(email="canceltest@example.com").first().id
    garage=Garage.query.filter_by(offers_towing=True).first()
    def booking(code,status="Final billing",amount=1001.20):
        b=ServiceBooking(booking_code=code,user_id=uid,garage_id=garage.id,vehicle_number="TS09AB1234",scheduled_date="2027-01-02",status=status,estimated_amount=amount,final_amount=amount)
        db.session.add(b);db.session.commit();return b.id
    def dashboard():return client.get("/api/customer/dashboard").get_json()["data"]
    def initiate(bid,points=0):
        return client.post("/api/payments/create-intent",json={"entity_type":"booking","entity_id":bid,"method":"demo","redeem_points":points})
    def cancel(bid):
        return client.post("/api/payments/cancel-attempt",json={"entity_type":"booking","entity_id":bid})
    # Legacy cancelled and unpaid estimates should never appear as payment attempts.
    booking("CANCELLED-HISTORY","Cancelled",500)
    booking("UNPAID-ESTIMATE","Booking submitted",300)
    assert dashboard()["pending_payments"]==0
    prior=booking("PREVIOUS-PAID","Service completed",600)
    pid=initiate(prior).get_json()["data"]["payment_id"]
    assert client.post("/api/payments/verify",json={"payment_id":pid}).status_code==200
    assert dashboard()["previous_payments"]==600
    u=db.session.get(User,uid);u.loyalty_points=500;db.session.commit()
    active=booking("CANCEL-TEST")
    attempt=initiate(active,500).get_json()["data"]
    assert attempt["amount"]==951.2
    assert dashboard()["pending_payments"]==951.2
    assert dashboard()["rewards"]["balance"]==0
    assert cancel(active).status_code==200
    d=dashboard();assert d["pending_payments"]==0 and d["previous_payments"]==600 and d["rewards"]["balance"]==500
    assert d["payment_history"][0]["is_test_mode"] and not d["pending_payment_attempts"]
    assert cancel(active).status_code==200 and dashboard()["rewards"]["balance"]==500
    assert client.post("/api/payments/verify",json={"payment_id":attempt["payment_id"]}).status_code==409
    assert RewardTransaction.query.filter_by(booking_id=active,kind="redeem").count()==0
    assert cancel(prior).status_code==409
    # Unresolved hosted provider payments cannot safely be discarded.
    pending=Payment(payment_ref="PAY-PROVIDER-PENDING",user_id=uid,entity_type="booking",entity_id=active,gateway="cashfree_test",status="created",amount=1001.20,is_test_mode=True)
    db.session.add(pending);db.session.commit()
    assert cancel(active).status_code==409 and dashboard()["pending_payments"]==1001.2
    # Actual proximity is recomputed; remote records with misleading distance are discarded.
    uppal=(17.405,78.56)
    mock=[{"id":"near","name":"Mock nearby towing","lat":17.406,"lng":78.56,"distance_km":999},
          {"id":"far","name":"Mock distant towing","lat":17.38471,"lng":78.42482,"distance_km":1.7}]
    monkeypatch.setattr(towing,"discover",lambda *args,**kwargs:(mock,"Google Maps",""))
    r=client.get(f"/api/towing/providers?lat={uppal[0]}&lng={uppal[1]}&external=true").get_json()
    assert [row["id"] for row in r["external"]]==["near"]
    assert r["external"][0]["distance_km"]<1
    assert all(g["distance_km"]<=10 for g in r["data"])
    assert not any("Langar" in g["name"] for g in r["data"])
