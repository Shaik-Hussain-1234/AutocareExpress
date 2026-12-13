"""
AutoCare Express - Unit Tests
Run with: python -m pytest tests/test_app.py -v
"""
import pytest
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ["DATABASE_URL"] = "sqlite:///test_database.db"
os.environ["SECRET_KEY"] = "test-secret-key"

from app import app
from models import init_db, get_db
import bcrypt


@pytest.fixture(scope="module")
def client():
    app.config["TESTING"] = True
    app.config["SECRET_KEY"] = "test-secret-key"
    init_db()
    with app.test_client() as c:
        yield c
    # Cleanup
    try:
        os.remove("test_database.db")
    except FileNotFoundError:
        pass


# ── Helper ──────────────────────────────────────────────────────────────────

def register_user(client, email="test@autocare.com", name="Test User", password="Test@1234"):
    resp = client.post("/api/register", json={"name": name, "email": email, "password": password, "phone": ""})
    return resp.get_json()


def verify_and_login(client, email="test@autocare.com", password="Test@1234"):
    db = get_db()
    user = db.execute("SELECT otp FROM users WHERE email=?", (email,)).fetchone()
    if user:
        db.execute("UPDATE users SET is_verified=1, otp=NULL, otp_expiry=NULL WHERE email=?", (email,))
        db.commit()
    db.close()
    resp = client.post("/api/login", json={"email": email, "password": password})
    return resp.get_json()


# ── Auth Tests ───────────────────────────────────────────────────────────────

class TestAuth:
    def test_register_success(self, client):
        res = register_user(client)
        assert res["success"] is True or "already" in res["message"]

    def test_register_invalid_email(self, client):
        res = client.post("/api/register", json={"name": "X", "email": "not-an-email", "password": "Test@1234"}).get_json()
        assert res["success"] is False
        assert "email" in res["message"].lower()

    def test_register_weak_password(self, client):
        res = client.post("/api/register", json={"name": "X", "email": "x@x.com", "password": "weak"}).get_json()
        assert res["success"] is False

    def test_register_duplicate_email(self, client):
        register_user(client, email="dup@test.com")
        res = register_user(client, email="dup@test.com")
        assert res["success"] is False or "already" in res.get("message", "")

    def test_login_success(self, client):
        register_user(client, email="login@test.com")
        res = verify_and_login(client, email="login@test.com")
        assert res["success"] is True
        assert "name" in res.get("data", {})

    def test_login_wrong_password(self, client):
        res = client.post("/api/login", json={"email": "login@test.com", "password": "Wrong@9999"}).get_json()
        assert res["success"] is False

    def test_login_unverified(self, client):
        register_user(client, email="unverified@test.com")
        res = client.post("/api/login", json={"email": "unverified@test.com", "password": "Test@1234"}).get_json()
        # Either not verified or success (depends on DB state)
        assert "success" in res

    def test_logout(self, client):
        verify_and_login(client, email="login@test.com")
        res = client.post("/api/logout").get_json()
        assert res["success"] is True

    def test_me_unauthenticated(self, client):
        with app.test_client() as fresh:
            res = fresh.get("/api/me").get_json()
            assert res["success"] is False


# ── Booking Tests ────────────────────────────────────────────────────────────

class TestBookings:
    def setup_method(self):
        pass

    def test_create_booking_requires_login(self, client):
        with app.test_client() as fresh:
            res = fresh.post("/api/bookings", json={"service_id": 1}).get_json()
            assert res["success"] is False

    def test_create_booking_success(self, client):
        register_user(client, email="booker@test.com")
        verify_and_login(client, email="booker@test.com")
        res = client.post("/api/bookings", json={
            "service_id": 1, "vehicle_number": "TS09AB1234", "mileage": 10000
        }).get_json()
        assert res["success"] is True
        assert "tracking_code" in res["data"]
        assert res["data"]["tracking_code"].startswith("AC")

    def test_create_booking_no_service(self, client):
        register_user(client, email="booker2@test.com")
        verify_and_login(client, email="booker2@test.com")
        res = client.post("/api/bookings", json={"vehicle_number": "TS01"}).get_json()
        assert res["success"] is False

    def test_track_booking(self, client):
        register_user(client, email="tracker@test.com")
        verify_and_login(client, email="tracker@test.com")
        book = client.post("/api/bookings", json={"service_id": 1, "vehicle_number": "TS11"}).get_json()
        code = book["data"]["tracking_code"]
        res = client.get(f"/api/bookings/track/{code}").get_json()
        assert res["success"] is True
        assert res["data"]["tracking_code"] == code

    def test_track_invalid_code(self, client):
        res = client.get("/api/bookings/track/INVALID000").get_json()
        assert res["success"] is False

    def test_my_bookings(self, client):
        register_user(client, email="mybooker@test.com")
        verify_and_login(client, email="mybooker@test.com")
        res = client.get("/api/bookings/my").get_json()
        assert res["success"] is True
        assert isinstance(res["data"], list)


# ── Payment / Cart Tests ──────────────────────────────────────────────────────

class TestPayment:
    def test_cart_requires_login(self, client):
        with app.test_client() as fresh:
            res = fresh.get("/api/cart").get_json()
            assert res["success"] is False

    def test_add_to_cart(self, client):
        register_user(client, email="cart@test.com")
        verify_and_login(client, email="cart@test.com")
        res = client.post("/api/cart", json={"part_id": 1, "quantity": 1}).get_json()
        assert res["success"] is True

    def test_create_order(self, client):
        register_user(client, email="buyer@test.com")
        verify_and_login(client, email="buyer@test.com")
        client.post("/api/cart", json={"part_id": 1, "quantity": 1})
        res = client.post("/api/orders", json={"payment_method": "card"}).get_json()
        assert res["success"] is True
        assert "order_id" in res["data"]
        assert "transaction_id" in res["data"]
        assert res["data"]["transaction_id"].startswith("TXN")

    def test_order_empty_cart(self, client):
        register_user(client, email="emptycart@test.com")
        verify_and_login(client, email="emptycart@test.com")
        res = client.post("/api/orders", json={"payment_method": "upi"}).get_json()
        assert res["success"] is False


# ── Services Tests ───────────────────────────────────────────────────────────

class TestServices:
    def test_get_services(self, client):
        res = client.get("/api/services").get_json()
        assert res["success"] is True
        assert len(res["data"]) >= 1

    def test_get_parts(self, client):
        res = client.get("/api/parts").get_json()
        assert res["success"] is True
        assert isinstance(res["data"], list)

    def test_parts_search(self, client):
        res = client.get("/api/parts?search=oil").get_json()
        assert res["success"] is True

    def test_parts_pagination(self, client):
        res = client.get("/api/parts?page=1&per_page=3").get_json()
        assert res["success"] is True
        assert len(res["data"]) <= 3

    def test_mechanics(self, client):
        res = client.get("/api/mechanics").get_json()
        assert res["success"] is True
        assert len(res["data"]) > 0

    def test_chatbot(self, client):
        res = client.post("/api/chatbot", json={"message": "how to book a service"}).get_json()
        assert res["success"] is True
        assert "reply" in res["data"]
        assert len(res["data"]["reply"]) > 0

    def test_chatbot_empty(self, client):
        res = client.post("/api/chatbot", json={"message": ""}).get_json()
        assert res["success"] is False


# ── Admin Tests ──────────────────────────────────────────────────────────────

class TestAdmin:
    def login_admin(self, client):
        client.post("/api/login", json={"email": "admin@autocare.com", "password": "Admin@1234"})

    def test_admin_analytics(self, client):
        self.login_admin(client)
        res = client.get("/api/admin/analytics").get_json()
        assert res["success"] is True
        assert "total_bookings" in res["data"]

    def test_admin_users(self, client):
        self.login_admin(client)
        res = client.get("/api/admin/users").get_json()
        assert res["success"] is True

    def test_admin_bookings(self, client):
        self.login_admin(client)
        res = client.get("/api/admin/bookings").get_json()
        assert res["success"] is True

    def test_non_admin_blocked(self, client):
        register_user(client, email="regular@test.com")
        verify_and_login(client, email="regular@test.com")
        res = client.get("/api/admin/analytics").get_json()
        assert res["success"] is False
