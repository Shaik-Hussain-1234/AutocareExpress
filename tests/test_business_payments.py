import base64
from urllib.parse import urlparse,parse_qs
import cv2
import numpy as np
from config import TestingConfig
from app import create_app
from extensions import db
from models import Order,OrderItem,Garage,ServiceBooking,Invoice


def test_merchant_payments_and_location(monkeypatch):
    monkeypatch.setattr(TestingConfig,"SQLALCHEMY_DATABASE_URI","sqlite://")
    app=create_app("testing")
    app.config.update(PAYMENT_MODE="test")
    with app.app_context():
        db.create_all()
        clients={}
        ids={}
        password="Fixture!999"
        for i,role in enumerate(("mechanic","seller","customer")):
            c=app.test_client()
            clients[role]=c
            r=c.post("/api/register",json=dict(name=role,email=role+"@example.org",phone="989898989"+str(i),password=password,role=role))
            assert r.status_code==201,r.json
            ids[role]=r.json["user"]["id"]
            if role=="customer":
                assert c.get("/api/business/settings").status_code==403
                continue
            assert c.get("/business/payments").status_code==200
            url="/api/business/settings"
            assert c.post(url,json=dict(action="location",lat=17.42,lng=78.44,password=password)).status_code==200
            assert c.get(url).json["data"]["lat"]==17.42
            data=dict(action="save",payee="Fixture",vpa=role+"@example",password=password)
            assert c.post(url,json=dict(data,password="bad")).status_code==403
            assert c.post(url,json=data).status_code==200
            assert not c.get(url).json["data"]["image"]
        customer=clients["customer"]
        order=Order(order_number="Fixture111",user_id=ids["customer"],subtotal=100,tax_amount=18,total_amount=118)
        order.items.append(OrderItem(seller_id=ids["seller"],product_name="Test",quantity=1,unit_price=100,line_total=118))
        booking=ServiceBooking(booking_code="Fixture222",garage_id=Garage.query.first().id,user_id=ids["customer"],vehicle_number="TS09AA1111",scheduled_date="2027-05-20",status="Final billing",final_amount=118)
        db.session.add_all([order,booking])
        db.session.commit()
        intent="/api/payments/create-intent"
        assert customer.post(intent,json=dict(entity_type="order",entity_id=order.id,method="direct")).status_code==400
        app.config["DIRECT_UPI_ENABLED"]=True
        for role in ("mechanic","seller"):
            c=clients[role]
            assert not c.get(url).json["data"]["image"]
            data=dict(action="save",payee="Fixture",vpa=role+"@example",password=password)
            assert c.post(url,json=data).status_code==400
            assert c.post(url,json=dict(data,activate=True)).status_code==200
            assert c.get(url).json["data"]["image"].startswith("data:image/png;base64,")
        assert app.config["PAYMENT_MODE"]=="test"
        for n,(kind,obj,owner,other) in enumerate([("booking",booking,"mechanic","seller"),("order",order,"seller","mechanic")]):
            payload=dict(entity_type=kind,entity_id=obj.id,method="direct")
            assert customer.get("/api/payments/context",query_string=payload).json["data"]["direct_available"]
            r=customer.post(intent,json=payload)
            assert r.status_code==200,r.json
            result=r.json["data"]
            assert not result["is_test_mode"]
            code=result["direct"]
            img=cv2.imdecode(np.frombuffer(base64.b64decode(code["png"].split(",")[1]),dtype=np.uint8),0)
            uri=cv2.QRCodeDetector().detectAndDecode(img)[0]
            assert uri==code["uri"]
            fields=parse_qs(urlparse(uri).query)
            assert fields["pa"]==[owner+"@example"] and fields["am"]==["118.00"]
            pid=result["payment_id"]
            assert customer.post(intent,json=payload).json["data"]["payment_id"]==pid
            assert customer.post("/api/payments/verify",json={"payment_id":pid}).status_code==409
            endpoint="/api/business/upi/"+str(pid)
            details=dict(action="received",password=password,utr="12345678901"+str(n))
            assert clients[other].post(endpoint,json=details).status_code==404
            assert customer.post(endpoint,json=details).status_code==403
            assert clients[owner].post(url,json=dict(action="remove",password=password)).status_code==409
            assert clients[owner].get(url).json["data"]["pending"][0]["id"]==pid
            assert clients[owner].post(endpoint,json=details).status_code==200
            assert clients[owner].post(endpoint,json=details).status_code==409
            assert obj.payment_status.lower()=="paid"
        assert Invoice.query.count()==2
