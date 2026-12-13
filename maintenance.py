"""
maintenance.py – Intelligent Vehicle Maintenance Prediction Engine
AutoCare Express – Advanced Automotive Service Platform

This module computes vehicle health scores and maintenance predictions
based on odometer readings, service history, and configurable maintenance rules.
"""

from datetime import datetime, timedelta
from models import get_db


# ─── Status thresholds ────────────────────────────────────────────────────────

STATUS_HEALTHY   = "Healthy"
STATUS_UPCOMING  = "Upcoming"
STATUS_DUE_SOON  = "Due Soon"
STATUS_OVERDUE   = "Overdue"
STATUS_INSPECT   = "Inspection Required"
STATUS_UNKNOWN   = "Unknown"

SCORE_EXCELLENT  = (90, 100, "Excellent", "#22C55E")
SCORE_GOOD       = (75, 89,  "Good",      "#84CC16")
SCORE_ATTENTION  = (50, 74,  "Needs Attention", "#F59E0B")
SCORE_SERVICE    = (0,  49,  "Service Recommended", "#EF4444")


def get_maintenance_status(last_date_str, last_km, current_km, interval_km, interval_days):
    """
    Determines the maintenance status of a component.

    Returns: (status_string, pct_used, days_remaining, km_remaining, next_due_date, next_due_km)
    """
    today = datetime.utcnow().date()
    last_date = None
    if last_date_str:
        try:
            last_date = datetime.strptime(last_date_str[:10], "%Y-%m-%d").date()
        except ValueError:
            pass

    # Compute km-based progress
    km_used   = max(0, (current_km or 0) - (last_km or 0))
    km_pct    = (km_used / interval_km * 100) if interval_km else 0
    km_remain = max(0, interval_km - km_used) if interval_km else None
    next_km   = (last_km or 0) + interval_km if interval_km else None

    # Compute day-based progress
    days_used   = (today - last_date).days if last_date else None
    days_pct    = (days_used / interval_days * 100) if (interval_days and days_used is not None) else 0
    days_remain = max(0, interval_days - days_used) if (interval_days and days_used is not None) else None
    next_date   = (last_date + timedelta(days=interval_days)).isoformat() if (last_date and interval_days) else None

    # Overall pct (take the worse of the two)
    pct_used = max(km_pct, days_pct)

    # Determine status
    if last_date is None and (last_km is None or last_km == 0):
        status = STATUS_UNKNOWN
    elif pct_used >= 110:
        status = STATUS_OVERDUE
    elif pct_used >= 90:
        status = STATUS_DUE_SOON
    elif pct_used >= 70:
        status = STATUS_UPCOMING
    else:
        status = STATUS_HEALTHY

    return {
        "status":       status,
        "pct_used":     min(round(pct_used, 1), 110),
        "km_used":      km_used,
        "km_remaining": km_remain,
        "days_remaining": days_remain,
        "next_due_date": next_date,
        "next_due_km":   next_km,
        "last_date":     last_date_str,
        "last_km":       last_km,
    }


def _status_score(status, pct_used):
    """Convert a component status to a score contribution (0-100)."""
    if status == STATUS_HEALTHY:
        return 100 - min(pct_used * 0.3, 30)   # 70-100 depending on how fresh
    if status == STATUS_UPCOMING:
        return 65
    if status == STATUS_DUE_SOON:
        return 40
    if status == STATUS_OVERDUE:
        return 10
    if status == STATUS_INSPECT:
        return 50
    return 50   # Unknown – penalise slightly


def compute_predictions(vehicle_id):
    """
    Compute maintenance predictions for all components for a given vehicle.
    Returns a list of prediction dicts, one per maintenance rule component.
    """
    db = get_db()
    try:
        vehicle = db.execute(
            "SELECT * FROM vehicles WHERE id=?", (vehicle_id,)
        ).fetchone()
        if not vehicle:
            return []

        rules = db.execute(
            "SELECT * FROM maintenance_rules ORDER BY component"
        ).fetchall()

        predictions = []
        for rule in rules:
            comp = rule["component"]

            # Look up the most recent maintenance record for this component
            record = db.execute(
                """SELECT * FROM maintenance_records
                   WHERE vehicle_id=? AND component=?
                   ORDER BY service_date DESC, odometer_at_service DESC LIMIT 1""",
                (vehicle_id, comp)
            ).fetchone()

            last_date = None
            last_km   = None
            if record:
                last_date = record["service_date"]
                last_km   = record["odometer_at_service"]
            else:
                # Fall back to vehicle-level last service data
                if comp == "engine_oil":
                    last_date = vehicle["last_service_date"]
                    last_km   = vehicle["last_service_odometer"]

            info = get_maintenance_status(
                last_date,
                last_km,
                vehicle["current_odometer"],
                rule["interval_km"],
                rule["interval_days"]
            )
            info.update({
                "component":    comp,
                "display_name": rule["display_name"],
                "description":  rule["description"],
                "icon":         rule["icon"],
                "cost_min":     rule["estimated_cost_min"],
                "cost_max":     rule["estimated_cost_max"],
                "interval_km":  rule["interval_km"],
                "interval_days": rule["interval_days"],
            })
            predictions.append(info)

        return predictions
    finally:
        db.close()


def calculate_health_score(vehicle_id):
    """
    Calculate an overall vehicle health score (0–100) based on
    maintenance predictions, vehicle age, and mileage.

    Returns:
        {
          "score": int,
          "label": str,
          "color": str,
          "breakdown": [...],
          "overdue_count": int,
          "due_soon_count": int,
          "upcoming_count": int,
          "healthy_count": int,
          "unknown_count": int,
          "estimated_upcoming_cost": float,
        }
    """
    db = get_db()
    try:
        vehicle = db.execute(
            "SELECT * FROM vehicles WHERE id=?", (vehicle_id,)
        ).fetchone()
        if not vehicle:
            return None

        predictions = compute_predictions(vehicle_id)

        # Component weights (sum should approach 100)
        weights = {
            "engine_oil":       15,
            "brake_pads":       15,
            "battery":          12,
            "tyres":            12,
            "brake_fluid":      8,
            "air_filter":       6,
            "coolant":          6,
            "spark_plugs":      6,
            "timing_belt":      8,
            "transmission_oil": 5,
            "ac_filter":        4,
            "oil_filter":       3,
        }
        total_weight = sum(weights.values())

        counts = {
            STATUS_HEALTHY:  0,
            STATUS_UPCOMING: 0,
            STATUS_DUE_SOON: 0,
            STATUS_OVERDUE:  0,
            STATUS_UNKNOWN:  0,
            STATUS_INSPECT:  0,
        }
        weighted_score   = 0
        breakdown        = []
        upcoming_cost    = 0.0

        for pred in predictions:
            comp   = pred["component"]
            w      = weights.get(comp, 3)
            comp_s = _status_score(pred["status"], pred["pct_used"])
            weighted_score += (comp_s * w)
            counts[pred["status"]] = counts.get(pred["status"], 0) + 1

            if pred["status"] in (STATUS_DUE_SOON, STATUS_OVERDUE, STATUS_UPCOMING):
                upcoming_cost += pred.get("cost_max", 0)

            breakdown.append({
                "component":    pred["component"],
                "display_name": pred["display_name"],
                "status":       pred["status"],
                "pct_used":     pred["pct_used"],
                "score":        round(comp_s),
                "weight":       w,
                "icon":         pred["icon"],
            })

        raw_score = weighted_score / total_weight

        # Age-based penalty
        try:
            vehicle_age_years = (datetime.utcnow().year - int(vehicle["year"]))
            if vehicle_age_years > 10:
                raw_score = max(0, raw_score - 10)
            elif vehicle_age_years > 7:
                raw_score = max(0, raw_score - 5)
        except Exception:
            pass

        # Mileage-based penalty
        odometer = vehicle["current_odometer"] or 0
        if odometer > 150000:
            raw_score = max(0, raw_score - 10)
        elif odometer > 100000:
            raw_score = max(0, raw_score - 5)

        # Unknown penalty: missing info ≠ healthy
        unknown_pen = counts[STATUS_UNKNOWN] * 3
        raw_score = max(0, raw_score - unknown_pen)

        score = max(0, min(100, round(raw_score)))

        # Determine label and color
        if score >= 90:
            label, color = "Excellent", "#22C55E"
        elif score >= 75:
            label, color = "Good", "#84CC16"
        elif score >= 50:
            label, color = "Needs Attention", "#F59E0B"
        else:
            label, color = "Service Recommended", "#EF4444"

        return {
            "score":                  score,
            "label":                  label,
            "color":                  color,
            "breakdown":              breakdown,
            "overdue_count":          counts[STATUS_OVERDUE],
            "due_soon_count":         counts[STATUS_DUE_SOON],
            "upcoming_count":         counts[STATUS_UPCOMING],
            "healthy_count":          counts[STATUS_HEALTHY],
            "unknown_count":          counts[STATUS_UNKNOWN],
            "estimated_upcoming_cost": round(upcoming_cost, 2),
            "vehicle_id":             vehicle_id,
        }
    finally:
        db.close()


def get_service_history(vehicle_id, limit=50):
    """Return full service history for a vehicle, most recent first."""
    db = get_db()
    try:
        rows = db.execute(
            """SELECT mr.*, sc.name as center_name
               FROM maintenance_records mr
               LEFT JOIN service_centers sc ON mr.service_center_id = sc.id
               WHERE mr.vehicle_id=?
               ORDER BY mr.service_date DESC, mr.id DESC LIMIT ?""",
            (vehicle_id, limit)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        db.close()


def get_all_maintenance_alerts():
    """
    Scan all active vehicles and return those with due-soon or overdue components.
    Used by admin dashboard and notification scheduler.
    """
    db = get_db()
    try:
        vehicles = db.execute(
            """SELECT v.*, u.name as user_name, u.email, u.phone
               FROM vehicles v JOIN users u ON v.user_id=u.id
               WHERE v.is_active=1"""
        ).fetchall()

        alerts = []
        for v in vehicles:
            preds = compute_predictions(v["id"])
            critical = [p for p in preds if p["status"] in (STATUS_OVERDUE, STATUS_DUE_SOON)]
            if critical:
                alerts.append({
                    "vehicle_id":    v["id"],
                    "vehicle":       f"{v['brand']} {v['model']} ({v['year']})",
                    "reg_number":    v["reg_number"],
                    "user_name":     v["user_name"],
                    "email":         v["email"],
                    "phone":         v["phone"],
                    "critical_items": critical,
                    "count":         len(critical),
                })
        return alerts
    finally:
        db.close()
