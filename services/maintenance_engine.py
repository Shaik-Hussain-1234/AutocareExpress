import json
import os
from functools import lru_cache
from datetime import datetime, timezone, date
from decimal import Decimal
from extensions import db
from models import ComponentHealthRecord, MaintenancePrediction, MaintenanceRecord, MaintenanceRule, Vehicle

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
METRICS_PATH = os.path.join(BASE_DIR, "ml", "models", "maintenance_metrics.json")


def get_ml_metadata() -> dict:
    if os.path.exists(METRICS_PATH):
        try:
            with open(METRICS_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "model_version": "schedule-baseline-v1",
        "classifier_accuracy": None,
        "status": "Manufacturer schedule engine active; run ml/train_maintenance_ml.py to train ML artifacts.",
    }


def calculate_health_score(vehicle_id: int) -> dict:
    v = db.session.get(Vehicle, vehicle_id)
    if not v:
        return {"overall_score": None, "breakdown": [], "status_counts": {}}

    rules = MaintenanceRule.query.all()
    records = MaintenanceRecord.query.filter_by(vehicle_id=vehicle_id).all()
    comp_records = {c.component: c for c in ComponentHealthRecord.query.filter_by(vehicle_id=vehicle_id).all()}

    rec_by_comp = {}
    for r in records:
        rec_by_comp.setdefault(r.component, []).append(r)

    breakdown = []
    counts = {"green": 0, "yellow": 0, "red": 0, "grey": 0}
    score_sum = 0
    scored_items = 0

    odo = int(v.current_odometer or 0)
    last_odo = int(v.last_service_odometer or 0)
    km_since = max(0, odo - last_odo)

    for rule in rules:
        comp = rule.component
        crec = comp_records.get(comp)
        hist = rec_by_comp.get(comp, [])

        if crec and crec.status in ("green", "yellow", "red"):
            status = crec.status
            source = crec.assessment_source or "Mechanic Inspection"
            action = crec.condition_note or rule.description
            last_insp = crec.last_inspection_date
            last_repl = crec.last_replacement_date
        elif hist:
            latest = sorted(hist, key=lambda x: x.service_date, reverse=True)[0]
            delta_km = max(0, odo - int(latest.odometer_at_service or 0))
            if rule.interval_km and delta_km >= rule.interval_km:
                status = "red"
                action = f"Overdue by {delta_km - rule.interval_km} km. {rule.description}"
            elif rule.interval_km and delta_km >= int(rule.interval_km * 0.8):
                status = "yellow"
                action = f"Approaching {rule.interval_km} km interval ({delta_km} km driven)."
            else:
                status = "green"
                action = "Within recommended maintenance interval."
            source = "Service History + Manufacturer Schedule"
            last_insp = latest.service_date
            last_repl = latest.service_date if latest.parts_replaced else None
        elif odo > 0 and rule.interval_km:
            if km_since >= rule.interval_km:
                status = "red"
                action = f"Overdue based on {km_since} km since last recorded service."
            elif km_since >= int(rule.interval_km * 0.75):
                status = "yellow"
                action = f"Inspection recommended soon ({km_since} km since last service)."
            else:
                status = "green" if v.last_service_date else "grey"
                action = rule.description if status == "grey" else "Within schedule."
            source = "Odometer + Manufacturer Schedule"
            last_insp = v.last_service_date
            last_repl = None
        else:
            status = "grey"
            source = "Insufficient Information"
            action = "Record odometer or book an initial inspection."
            last_insp = None
            last_repl = None

        counts[status] += 1
        if status == "green":
            score_sum += 100
            scored_items += 1
        elif status == "yellow":
            score_sum += 65
            scored_items += 1
        elif status == "red":
            score_sum += 25
            scored_items += 1

        breakdown.append({
            "component": comp,
            "component_label": rule.display_name,
            "status": status,
            "last_inspection": last_insp,
            "last_replacement": last_repl,
            "recommended_interval_km": rule.interval_km,
            "recommended_interval_days": rule.interval_days,
            "condition": action,
            "recommended_action": action,
            "estimated_cost": float(rule.estimated_cost_min or 0),
            "estimated_cost_max": float(rule.estimated_cost_max or 0),
            "assessment_source": source,
            "recommended_service_slug": rule.recommended_service_slug,
        })

    overall = int(round(score_sum / scored_items)) if scored_items > 0 else None
    return {"overall_score": overall, "breakdown": breakdown, "status_counts": counts}


def compute_predictions(vehicle_id: int) -> list:
    health = calculate_health_score(vehicle_id)
    preds = []
    for item in health.get("breakdown", []):
        urgency = "Overdue" if item["status"] == "red" else ("Due Soon" if item["status"] == "yellow" else ("Unknown" if item["status"]=="grey" else "OK"))
        preds.append({
            "component": item["component"],
            "title": item["component_label"],
            "status": item["status"],
            "urgency": urgency,
            "estimated_cost": item["estimated_cost"],
            "explanation": item["recommended_action"],
            "recommended_service_slug": item.get("recommended_service_slug"),
        })
    return preds


@lru_cache(maxsize=1)
def _load_models():
    import joblib
    base=os.path.join(BASE_DIR,"ml","models")
    return joblib.load(os.path.join(base,"maintenance_classifier.joblib")),joblib.load(os.path.join(base,"maintenance_regressor.joblib"))

def infer_general_maintenance(vehicle_id):
    """Experimental schedule-trained models: advisory, not physical diagnosis."""
    import pandas as pd
    from flask import current_app
    v=db.session.get(Vehicle,vehicle_id)
    if not v or not v.last_service_date or not v.current_odometer:
        return {"status":"insufficient_data","message":"Add the last service date, odometer and service history to enable model inference."}
    try:
        days=(date.today()-date.fromisoformat(v.last_service_date[:10])).days
        if days<0 or v.current_odometer < (v.last_service_odometer or 0):raise ValueError("Invalid recorded service data")
        freq={"light":"low","heavy":"high"}.get(v.driving_frequency,v.driving_frequency or "moderate")
        fuel=v.fuel_type or "petrol"
        features={"vehicle_age_years":max(0,date.today().year-v.mfg_year),"total_km":v.current_odometer,"km_since_last_service":max(0,v.current_odometer-(v.last_service_odometer or 0)),"days_since_last_service":days,"fuel_type":fuel,"driving_frequency":freq,"previous_replacements":MaintenanceRecord.query.filter_by(vehicle_id=v.id).filter(MaintenanceRecord.parts_replaced.isnot(None),MaintenanceRecord.parts_replaced!="").count(),"reported_symptoms_count":0,"mechanic_flagged_issues":min(3,ComponentHealthRecord.query.filter_by(vehicle_id=v.id,status="red").count()),"manufacturer_interval_km":15000 if fuel=="electric" else 10000}
        X=pd.DataFrame([features])
        cls,reg=_load_models()
        label=int(cls.predict(X)[0]); remaining=max(0,int(reg.predict(X)[0]))
        return {"status":"model_inference","urgency":["Up to date","Recommended soon","Urgent / overdue"][label],"remaining_km":remaining,
            "confidence":round(float(max(cls.predict_proba(X)[0])),3),"source":"Experimental schedule-trained classifier and regressor","model_version":get_ml_metadata().get("model_version"),"limitations":"Schedule-derived data, no sensor readings or real fleet validation. Confirm with a mechanic."}
    except Exception:
        current_app.logger.exception("Maintenance inference unavailable")
        return {"status":"rule_fallback","message":"Model inference unavailable; schedule and inspection guidance remains active."}

def run_ml_prediction_for_vehicle(vehicle_id: int) -> list:
    preds = compute_predictions(vehicle_id)
    ml=infer_general_maintenance(vehicle_id)
    MaintenancePrediction.query.filter_by(vehicle_id=vehicle_id).delete()
    for p in preds:
        if p["component"]=="general":
            p["model_assessment"]=ml
        if p["status"] in ("red", "yellow"):
            db.session.add(MaintenancePrediction(vehicle_id=vehicle_id,component=p["component"],urgency=p["urgency"],estimated_cost=Decimal(str(p["estimated_cost"] or 0)),explanation=p["explanation"],model_version="schedule-rules-v1"))
    if ml["status"]=="model_inference":
        v=db.session.get(Vehicle,vehicle_id)
        db.session.add(MaintenancePrediction(vehicle_id=vehicle_id,component="experimental_ml_general",urgency=ml["urgency"],predicted_due_km=v.current_odometer+ml["remaining_km"],explanation=ml["limitations"],model_version=ml["model_version"]))
    db.session.commit()
    return preds
