"""
ml/train_maintenance_ml.py – Reproducible ML Training & Evaluation Pipeline
Trains Decision Tree, Random Forest, and Gradient Boosting models on the
manufacturer-schedule-derived experimental dataset, compares against a Rule
Baseline, logs confusion matrix / precision / recall / F1 / MAE / RMSE,
and persists the best pipeline + evaluation metrics without data leakage.
"""

import json
import os
import sys
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.base import clone
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    precision_score,
    recall_score,
    root_mean_squared_error,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "datasets")
MODEL_DIR = os.path.join(BASE_DIR, "models")
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(MODEL_DIR, exist_ok=True)

MODEL_VERSION = "v1.0-experimental-schedule-ml"


def generate_schedule_derived_dataset(n_samples: int = 2400, seed: int = 42) -> pd.DataFrame:
    """
    Generate an explicit, reproducible experimental dataset derived from standard
    Indian OEM maintenance schedules (10k km / 365 days oil & general service).
    Injects realistic missing values (~5%) to test preprocessing & imputation.
    """
    rng = np.random.default_rng(seed)
    fuel_types = rng.choice(["petrol", "diesel", "cng", "electric"], size=n_samples, p=[0.55, 0.28, 0.12, 0.05])
    driving_freq = rng.choice(["low", "moderate", "high", "commercial"], size=n_samples, p=[0.2, 0.45, 0.25, 0.10])
    vehicle_age = rng.integers(0, 14, size=n_samples)
    total_km = (vehicle_age * rng.integers(5000, 15000, size=n_samples)) + rng.integers(500, 8000, size=n_samples)
    km_since_svc = rng.integers(0, 13500, size=n_samples)
    days_since_svc = rng.integers(0, 440, size=n_samples)
    prev_replacements = rng.integers(0, 8, size=n_samples)
    reported_symptoms = rng.choice([0, 1, 2, 3], size=n_samples, p=[0.65, 0.20, 0.10, 0.05])
    mechanic_issues = rng.choice([0, 1, 2, 3], size=n_samples, p=[0.70, 0.18, 0.08, 0.04])
    interval_km = np.where(fuel_types == "electric", 15000, 10000)

    # Compute schedule wear ratio + operating stress
    freq_mult = np.select(
        [driving_freq == "low", driving_freq == "moderate", driving_freq == "high", driving_freq == "commercial"],
        [0.90, 1.0, 1.15, 1.30],
    )
    wear_ratio = np.maximum(km_since_svc / interval_km, days_since_svc / 365.0) * freq_mult
    stress_score = wear_ratio + (reported_symptoms * 0.18) + (mechanic_issues * 0.22) + (vehicle_age * 0.015)

    # Urgency classification target: 0=Up to date, 1=Recommended Soon, 2=Urgent / Overdue
    urgency = np.where(stress_score >= 1.05, 2, np.where(stress_score >= 0.72, 1, 0))

    # Regression target: estimated remaining km until next critical maintenance
    remaining_km = np.maximum(0.0, (interval_km / freq_mult) - km_since_svc - (reported_symptoms * 800) - (mechanic_issues * 1000))

    df = pd.DataFrame({
        "vehicle_age_years": vehicle_age.astype(float),
        "total_km": total_km.astype(float),
        "km_since_last_service": km_since_svc.astype(float),
        "days_since_last_service": days_since_svc.astype(float),
        "fuel_type": fuel_types,
        "driving_frequency": driving_freq,
        "previous_replacements": prev_replacements.astype(float),
        "reported_symptoms_count": reported_symptoms.astype(float),
        "mechanic_flagged_issues": mechanic_issues.astype(float),
        "manufacturer_interval_km": interval_km.astype(float),
        "urgency_class": urgency,
        "estimated_km_to_next_service": np.round(remaining_km, 1),
    })

    # Inject controlled missing values to verify imputer pipeline
    for col in ["days_since_last_service", "previous_replacements"]:
        mask = rng.random(n_samples) < 0.05
        df.loc[mask, col] = np.nan

    csv_path = os.path.join(DATA_DIR, "maintenance_schedule_experimental.csv")
    df.to_csv(csv_path, index=False)
    return df


def rule_baseline_predict(df_X: pd.DataFrame) -> np.ndarray:
    """Simple deterministic manufacturer rule baseline (10,000 km or 365 days)."""
    km_ratio = df_X["km_since_last_service"].fillna(0) / df_X["manufacturer_interval_km"].fillna(10000)
    day_ratio = df_X["days_since_last_service"].fillna(0) / 365.0
    ratio = np.maximum(km_ratio, day_ratio)
    return np.where(ratio >= 1.0, 2, np.where(ratio >= 0.7, 1, 0))


def train_and_evaluate():
    df = generate_schedule_derived_dataset()

    feature_cols = [
        "vehicle_age_years",
        "total_km",
        "km_since_last_service",
        "days_since_last_service",
        "fuel_type",
        "driving_frequency",
        "previous_replacements",
        "reported_symptoms_count",
        "mechanic_flagged_issues",
        "manufacturer_interval_km",
    ]
    X = df[feature_cols]
    y_cls = df["urgency_class"]
    y_reg = df["estimated_km_to_next_service"]

    # Split BEFORE any preprocessing to prevent leakage
    X_train, X_test, y_cls_train, y_cls_test, y_reg_train, y_reg_test = train_test_split(
        X, y_cls, y_reg, test_size=0.20, random_state=42, stratify=y_cls
    )

    num_cols = [c for c in feature_cols if c not in ("fuel_type", "driving_frequency")]
    cat_cols = ["fuel_type", "driving_frequency"]

    preprocessor = ColumnTransformer([
        ("num", Pipeline([("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]), num_cols),
        ("cat", Pipeline([("imputer", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(handle_unknown="ignore"))]), cat_cols),
    ])

    # Baseline evaluation
    baseline_pred = rule_baseline_predict(X_test)
    results = {
        "model_version": MODEL_VERSION,
        "dataset_type": "experimental_manufacturer_schedule_derived",
        "dataset_size": len(df),
        "train_size": len(X_train),
        "test_size": len(X_test),
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        "baseline_rule": {
            "accuracy": round(float(accuracy_score(y_cls_test, baseline_pred)), 4),
            "precision_macro": round(float(precision_score(y_cls_test, baseline_pred, average="macro", zero_division=0)), 4),
            "recall_macro": round(float(recall_score(y_cls_test, baseline_pred, average="macro", zero_division=0)), 4),
            "f1_macro": round(float(f1_score(y_cls_test, baseline_pred, average="macro", zero_division=0)), 4),
        },
        "classifiers": {},
    }

    candidates = {
        "decision_tree": DecisionTreeClassifier(max_depth=8, min_samples_leaf=5, random_state=42),
        "random_forest": RandomForestClassifier(n_estimators=150, max_depth=12, random_state=42),
        "gradient_boosting": GradientBoostingClassifier(n_estimators=120, learning_rate=0.08, max_depth=4, random_state=42),
    }

    best_name = None
    best_f1 = -1.0
    best_pipe = None

    for name, clf in candidates.items():
        pipe = Pipeline([("prep", clone(preprocessor)), ("clf", clf)])
        pipe.fit(X_train, y_cls_train)
        preds = pipe.predict(X_test)
        f1_m = float(f1_score(y_cls_test, preds, average="macro", zero_division=0))
        results["classifiers"][name] = {
            "accuracy": round(float(accuracy_score(y_cls_test, preds)), 4),
            "precision_macro": round(float(precision_score(y_cls_test, preds, average="macro", zero_division=0)), 4),
            "recall_macro": round(float(recall_score(y_cls_test, preds, average="macro", zero_division=0)), 4),
            "f1_macro": round(f1_m, 4),
            "confusion_matrix": confusion_matrix(y_cls_test, preds).tolist(),
            "classification_report": classification_report(y_cls_test, preds, output_dict=True, zero_division=0),
        }
        if f1_m > best_f1:
            best_f1 = f1_m
            best_name = name
            best_pipe = pipe

    # Regression model for remaining km
    reg_pipe = Pipeline([
        ("prep", clone(preprocessor)),
        ("reg", RandomForestRegressor(n_estimators=120, max_depth=12, random_state=42)),
    ])
    reg_pipe.fit(X_train, y_reg_train)
    reg_preds = reg_pipe.predict(X_test)
    results["regressor"] = {
        "algorithm": "random_forest_regressor",
        "mae_km": round(float(mean_absolute_error(y_reg_test, reg_preds)), 2),
        "rmse_km": round(float(root_mean_squared_error(y_reg_test, reg_preds)), 2),
    }
    results["selected_classifier"] = best_name

    joblib.dump(best_pipe, os.path.join(MODEL_DIR, "maintenance_classifier.joblib"))
    joblib.dump(reg_pipe, os.path.join(MODEL_DIR, "maintenance_regressor.joblib"))
    with open(os.path.join(MODEL_DIR, "maintenance_metrics.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(f"Trained maintenance models ({MODEL_VERSION}). Selected classifier: {best_name} (F1={best_f1:.4f})")
    return results


if __name__ == "__main__":
    train_and_evaluate()
