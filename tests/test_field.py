from datetime import datetime, timedelta
from tests.test_app import app, client, _register_and_login
from routes.bookings import IST


def test_workshop_prices_and_hours(client):
    _register_and_login(client,"Workshop","worker@example.org","9876000101","Pass@1234","mechanic")
    data = client.get("/api/mechanic/dashboard").json["data"]
    gid = data["garage"]["id"]
    sid = data["catalogue"][0]["id"]
    assert client.put("/api/mechanic/garage",json=dict(opening_time="10 AM",closing_time="4 PM",service_prices={str(sid):731},towing_base_charge=700)).status_code == 200
    day = (datetime.now(IST).date()+timedelta(days=3)).isoformat()
    slots = client.get(f"/api/garages/{gid}/slots?date={day}").json["data"]
    assert [s["time_slot"] for s in slots] == ["11:00 AM","02:00 PM"]
    garage = next(g for g in client.get("/api/garages").json["data"] if g["id"]==gid)
    assert garage["service_prices"][str(sid)]==731 and garage["towing_base_charge"]==700
    client.post("/api/logout")
    _register_and_login(client,"Driver","driver@example.org","9876000103","Pass@1234")
    payload = dict(vehicle_number="TS08AZ0077",service_ids=[sid],garage_id=gid,scheduled_date=day,time_slot="11:00 AM")
    assert client.post("/api/bookings",json=dict(payload,expected_estimate="700.00")).status_code==409
    booked = client.post("/api/bookings",json=dict(payload,expected_estimate="731.00"))
    assert booked.status_code==201,booked.json
    assert client.get("/api/bookings/my").json["data"][0]["estimated_amount"]==731


def test_inclusive_order_and_review_gate(client):
    _register_and_login(client,"Buyer","buyer@example.org","9876000102","Pass@1234")
    product = client.get("/api/parts").json["data"][0]
    pid = product["id"]
    assert client.post("/api/reviews",json=dict(target_type="product",target_id=pid,rating=5)).status_code==400
    assert client.get("/api/reviews").json["choices"]==[]
    client.post("/api/cart",json=dict(product_id=pid,quantity=1))
    cart=client.get("/api/cart").json["data"]
    assert cart["total_amount"]==round(product["selling_price"]+cart["shipping_fee"],2)
    order=client.post("/api/orders",json=dict(payment_method="cod",shipping_address=dict(name="Buyer",phone="9876000102",line1="Main Road",city="Hyderabad",pincode="500081")))
    assert order.json["data"]["total_amount"]==cart["total_amount"]
