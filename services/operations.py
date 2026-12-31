"""Shared appointment and GST-inclusive catalogue rules."""
from datetime import datetime
from decimal import Decimal


def clock(value):
    for fmt in ("%I:%M %p", "%H:%M", "%I %p"):
        try:
            return datetime.strptime(str(value).strip().upper(), fmt).time()
        except ValueError:
            pass
    raise ValueError("Invalid time")


def within_hours(garage, slot):
    if not garage or not garage.is_active or not garage.is_available:
        return False
    try:
        return clock(garage.opening_time) <= clock(slot) < clock(garage.closing_time)
    except ValueError:
        return False


def included_tax(gross, rate):
    return (gross * rate / (100 + rate)).quantize(Decimal("0.01"))


def price(value):
    try:
        amount = Decimal(str(value))
        if amount.is_finite() and 0 < amount <= 99999999 and amount == amount.quantize(Decimal(".01")):
            return amount
    except ArithmeticError:
        pass
    raise ValueError("Invalid amount")
