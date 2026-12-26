import os
import click
from flask.cli import with_appcontext
from extensions import db
from models import Garage, MechanicProfile, SellerProfile, User


@click.group("maintenance")
def maintenance_cli():
    """Restricted backend CLI maintenance commands (no web admin dashboard)."""


@maintenance_cli.command("verify-provider")
@click.argument("email")
@with_appcontext
def verify_provider(email):
    u = User.query.filter_by(email=email.lower()).first()
    if not u:
        click.echo("User not found")
        return
    u.is_verified = True
    if u.role == "mechanic":
        mp = MechanicProfile.query.filter_by(user_id=u.id).first()
        if mp:
            mp.verification_status = "verified"
        Garage.query.filter_by(owner_user_id=u.id).update({"is_verified": True})
    elif u.role == "seller":
        sp = SellerProfile.query.filter_by(user_id=u.id).first()
        if sp:
            sp.verification_status = "verified"
    db.session.commit()
    click.echo(f"Verified provider {email}")

@maintenance_cli.command("reminders")
@with_appcontext
def reminders():
    from services.notification_service import run_scheduled_expiry_and_maintenance_reminders
    run_scheduled_expiry_and_maintenance_reminders()
    click.echo("Reminder check complete.")
