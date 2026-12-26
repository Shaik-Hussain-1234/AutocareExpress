"""Server-managed loyalty balance, only completed paid service bookings earn awards."""
from decimal import Decimal
from flask import current_app
from sqlalchemy.exc import IntegrityError
from extensions import db
from models import User, ServiceBooking, Payment, RewardTransaction

TIERS={500:50,1000:100,2000:500,3000:1000}
ELIGIBLE_STAGES={"Final billing","Ready for pickup or delivery","Vehicle delivered","Service completed"}

def wallet(uid):
    u=db.session.get(User,uid)
    balance=int(u.loyalty_points or 0)
    entries=RewardTransaction.query.filter_by(user_id=uid).order_by(RewardTransaction.id.desc()).limit(30).all()
    return {"balance":balance,"first_service":300,"later_service":200,
            "tiers":[{"points":p,"discount":v,"available":balance>=p} for p,v in TIERS.items()],
            "history":[{"booking_id":t.booking_id,"kind":t.kind,"points":t.points,"discount":float(t.discount),"created_at":t.created_at.isoformat()} for t in entries]}

def redeemed(booking_id):
    return RewardTransaction.query.filter_by(booking_id=booking_id,kind="redeem").first()

def checkout_rewards(b):
    tx=redeemed(b.id)
    pay=Payment.query.filter_by(entity_type="booking",entity_id=b.id).filter(Payment.status.in_(("created","pending_offline","paid"))).first()
    gross=Decimal(str(b.final_amount or b.estimated_amount or 0))
    discount=Decimal(tx.discount) if tx else Decimal("0")
    data=wallet(b.user_id)
    data.update(applied_points=abs(tx.points) if tx else 0,applied_discount=float(discount),eligible=bool(b.status in ELIGIBLE_STAGES and not pay and not tx and gross>1))
    for tier in data["tiers"]:
        tier["discount"]=min(tier["discount"],float(max(Decimal("0"),gross-Decimal("1.00"))))
    return data,discount

def reserve(b,points,gross):
    """Called inside same DB transaction as checkout intent. Not a cash withdrawal."""
    if points not in TIERS:raise ValueError("Select a valid rewards tier.")
    if b.status not in ELIGIBLE_STAGES or b.payment_status=="Paid":raise ValueError("Rewards are available at final service billing only.")
    existing=redeemed(b.id)
    if existing:
        if -existing.points==points:return Decimal(existing.discount)
        raise ValueError("A reward is already applied to this booking.")
    if Payment.query.filter_by(entity_type="booking",entity_id=b.id).filter(Payment.status.in_(("created","pending_offline","paid"))).first():raise ValueError("Payment already started. Retry the original checkout; rewards cannot change it.")
    # Prevent negative balances even for concurrent requests.
    discount=min(Decimal(TIERS[points]),Decimal(gross)-Decimal("1"))
    if discount<=0:raise ValueError("The payable amount is too low to use a reward.")
    updated=User.query.filter(User.id==b.user_id,User.loyalty_points>=points).update({User.loyalty_points:User.loyalty_points-points},synchronize_session=False)
    if not updated:raise ValueError("Not enough loyalty points.")
    db.session.add(RewardTransaction(user_id=b.user_id,booking_id=b.id,kind="redeem",points=-points,discount=discount))
    db.session.flush()
    return discount

def award_paid_completed(b):
    if not b or b.status!="Service completed" or b.payment_status!="Paid":return 0
    pay=Payment.query.filter_by(entity_type="booking",entity_id=b.id,status="paid").first()
    if not pay or pay.paid_amount<=0:return 0
    if pay.is_test_mode and not (current_app.config.get("LOCAL_DEMO_MODE") or current_app.config.get("TESTING")):return 0
    # Serialize loyalty changes by user, including first-service awards.
    u=User.query.filter_by(id=b.user_id).with_for_update().first()
    if not u or RewardTransaction.query.filter_by(booking_id=b.id,kind="earn").first():return 0
    prior=RewardTransaction.query.filter_by(user_id=u.id,kind="earn").first()
    points=200 if prior else 300
    try:
        with db.session.begin_nested():
            db.session.add(RewardTransaction(user_id=u.id,booking_id=b.id,kind="earn",points=points,discount=0))
            db.session.flush()
            User.query.filter_by(id=u.id).update({User.loyalty_points:User.loyalty_points+points},synchronize_session=False)
    except IntegrityError:
        return 0
    return points

def release_unpaid_reservation(booking_id,user_id):
    """Release the checkout-only reward hold after a safely cancelled attempt."""
    tx=RewardTransaction.query.filter_by(booking_id=booking_id,user_id=user_id,kind="redeem").with_for_update().first()
    if not tx:return 0
    if Payment.query.filter_by(entity_type="booking",entity_id=booking_id).filter(Payment.status.in_(("created","pending_offline","paid"))).first():return 0
    points=abs(tx.points)
    User.query.filter_by(id=user_id).update({User.loyalty_points:User.loyalty_points+points},synchronize_session=False)
    db.session.delete(tx)
    return points
