"""
damage_detection.py – AI Vehicle Damage Detection (Demo/Simulation Mode)
AutoCare Express – Advanced Automotive Service Platform

IMPORTANT DISCLAIMER:
This module operates in DEMO / PRELIMINARY ASSESSMENT mode.
It uses rule-based heuristics and simulated AI analysis.
Results are for demonstration purposes only and should NOT be treated
as a professional vehicle inspection or roadworthiness assessment.

For production use, integrate with:
- Google Cloud Vision API
- AWS Rekognition
- Custom YOLO model trained on vehicle damage datasets
"""

import os
import json
import hashlib
import random
from datetime import datetime
from PIL import Image, ImageStat
import logging

logger = logging.getLogger("autocare.damage")

# ─── Damage categories ────────────────────────────────────────────────────────

DAMAGE_TYPES = [
    {
        "id":           "scratch",
        "name":         "Surface Scratch",
        "description":  "Linear surface marks from contact with sharp objects",
        "severity_map": {"minor": "Light surface scratch, touch-up recommended",
                         "moderate": "Deep scratch exposing primer or metal",
                         "severe": "Long/deep scratch requiring panel respray"},
        "repair_cost":  {"minor": (500, 1500), "moderate": (1500, 4000), "severe": (4000, 12000)},
        "icon":         "fa-slash",
        "color":        "#F59E0B",
    },
    {
        "id":           "dent",
        "name":         "Dent / Deformation",
        "description":  "Panel deformation from impact or pressure",
        "severity_map": {"minor": "Small dent, can be fixed with PDR technique",
                         "moderate": "Medium dent requiring body filler",
                         "severe": "Large structural dent needing panel replacement"},
        "repair_cost":  {"minor": (1000, 3000), "moderate": (3000, 8000), "severe": (8000, 25000)},
        "icon":         "fa-car-crash",
        "color":        "#EF4444",
    },
    {
        "id":           "paint_damage",
        "name":         "Paint Damage",
        "description":  "Faded, peeled, or chipped paint areas",
        "severity_map": {"minor": "Minor paint chip or fade in small area",
                         "moderate": "Peeling or large fade area",
                         "severe": "Extensive paint damage or oxidation"},
        "repair_cost":  {"minor": (800, 2500), "moderate": (2500, 7000), "severe": (7000, 20000)},
        "icon":         "fa-paint-brush",
        "color":        "#8B5CF6",
    },
    {
        "id":           "broken_glass",
        "name":         "Glass / Windshield Damage",
        "description":  "Cracks, chips, or breaks in vehicle glass",
        "severity_map": {"minor": "Small chip, can be resin-repaired",
                         "moderate": "Crack requiring professional repair",
                         "severe": "Full windshield/glass replacement needed"},
        "repair_cost":  {"minor": (300, 800), "moderate": (800, 2500), "severe": (2500, 8000)},
        "icon":         "fa-window-restore",
        "color":        "#06B6D4",
    },
    {
        "id":           "bumper_damage",
        "name":         "Bumper Damage",
        "description":  "Impact damage to front or rear bumper",
        "severity_map": {"minor": "Scuff or minor deformation",
                         "moderate": "Crack or significant deformation",
                         "severe": "Complete bumper replacement needed"},
        "repair_cost":  {"minor": (1000, 3000), "moderate": (3000, 7000), "severe": (7000, 15000)},
        "icon":         "fa-shield-alt",
        "color":        "#F97316",
    },
    {
        "id":           "headlight_damage",
        "name":         "Headlight / Taillight Damage",
        "description":  "Cracked, broken, or fogged lighting units",
        "severity_map": {"minor": "Light fogging or minor crack",
                         "moderate": "Broken lens requiring replacement",
                         "severe": "Complete lighting assembly damage"},
        "repair_cost":  {"minor": (500, 1500), "moderate": (1500, 5000), "severe": (5000, 15000)},
        "icon":         "fa-lightbulb",
        "color":        "#EAB308",
    },
    {
        "id":           "mirror_damage",
        "name":         "Side Mirror Damage",
        "description":  "Broken, cracked, or missing side mirror",
        "severity_map": {"minor": "Mirror glass crack or minor housing damage",
                         "moderate": "Housing broken, needs replacement",
                         "severe": "Complete mirror assembly damage"},
        "repair_cost":  {"minor": (500, 1500), "moderate": (1500, 4000), "severe": (4000, 8000)},
        "icon":         "fa-eye",
        "color":        "#64748B",
    },
]

SEVERITY_LEVELS  = ["minor", "moderate", "severe"]
LOCATIONS        = [
    "Front left panel", "Front right panel", "Rear left panel", "Rear right panel",
    "Front bumper", "Rear bumper", "Hood / Bonnet", "Roof", "Driver side door",
    "Passenger side door", "Rear door left", "Rear door right",
    "Front windshield", "Rear windshield", "Left side mirror", "Right side mirror",
]
ACTIONS = {
    "minor":    "Schedule a cosmetic inspection. Touch-up or PDR (paintless dent repair) may be sufficient.",
    "moderate": "Book a body repair service. Professional assessment recommended within 30 days.",
    "severe":   "Immediate professional inspection required. This damage may affect vehicle safety.",
}


def _get_image_fingerprint(image_path):
    """Generate a deterministic hash from the image for reproducible demo results."""
    with open(image_path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def _analyze_image_properties(image_path):
    """
    Analyze basic image properties using PIL.
    Returns image metadata used to seed the demo analysis.
    """
    try:
        with Image.open(image_path) as img:
            img_rgb = img.convert("RGB")
            stat    = ImageStat.Stat(img_rgb)
            width, height = img.size
            mean_brightness = sum(stat.mean[:3]) / 3
            contrast        = sum(stat.stddev[:3]) / 3
            return {
                "width":      width,
                "height":     height,
                "brightness": mean_brightness,
                "contrast":   contrast,
                "aspect":     width / height if height else 1,
                "megapixels": round(width * height / 1_000_000, 2),
            }
    except Exception as e:
        logger.warning(f"PIL analysis failed: {e}")
        return {"width": 800, "height": 600, "brightness": 128, "contrast": 40, "aspect": 1.33, "megapixels": 0.5}


def analyze_damage(image_path, vehicle_id=None):
    """
    Perform demo vehicle damage analysis on the uploaded image.

    IMPORTANT: This is a DEMO/SIMULATION mode.
    Results are illustrative and should not be used for insurance or safety decisions.

    Returns a structured analysis result dict.
    """
    fingerprint = _get_image_fingerprint(image_path)
    seed_val    = int(fingerprint[:8], 16)
    rng         = random.Random(seed_val)

    props = _analyze_image_properties(image_path)

    # Determine how many damage types to "detect" (1-4 based on image contrast)
    contrast_factor = min(1.0, props["contrast"] / 60.0)
    n_damages = rng.randint(1, 3) + (1 if contrast_factor > 0.5 else 0)
    n_damages = min(n_damages, 4)

    # Select damage types
    selected_types = rng.sample(DAMAGE_TYPES, min(n_damages, len(DAMAGE_TYPES)))

    detections = []
    total_cost_min = 0
    total_cost_max = 0
    max_severity_idx = 0

    for dmg in selected_types:
        # Assign severity
        severity_weights = [0.45, 0.35, 0.20] if contrast_factor < 0.5 else [0.25, 0.45, 0.30]
        severity = rng.choices(SEVERITY_LEVELS, weights=severity_weights, k=1)[0]
        sev_idx  = SEVERITY_LEVELS.index(severity)
        max_severity_idx = max(max_severity_idx, sev_idx)

        # Confidence (higher for lower contrast, as it's "clearer")
        base_conf = rng.uniform(0.65, 0.95)
        confidence = round(base_conf, 2)

        # Location
        location  = rng.choice(LOCATIONS)
        cost_range = dmg["repair_cost"][severity]
        cost_min   = rng.randint(cost_range[0], int(cost_range[0] * 1.3))
        cost_max   = rng.randint(int(cost_range[1] * 0.8), cost_range[1])
        total_cost_min += cost_min
        total_cost_max += cost_max

        detections.append({
            "damage_type":   dmg["id"],
            "name":          dmg["name"],
            "description":   dmg["description"],
            "severity":      severity,
            "severity_desc": dmg["severity_map"][severity],
            "confidence":    confidence,
            "confidence_pct": int(confidence * 100),
            "location":      location,
            "icon":          dmg["icon"],
            "color":         dmg["color"],
            "repair_cost_min": cost_min,
            "repair_cost_max": cost_max,
            "action":        ACTIONS[severity],
        })

    # Sort by severity descending
    detections.sort(key=lambda x: SEVERITY_LEVELS.index(x["severity"]), reverse=True)

    overall_severity = SEVERITY_LEVELS[max_severity_idx].capitalize()
    health_impact    = [5, 15, 35][max_severity_idx]

    overall_action = ACTIONS[SEVERITY_LEVELS[max_severity_idx]]

    result = {
        "demo_mode":           True,
        "disclaimer":          (
            "⚠️ PRELIMINARY ASSESSMENT ONLY: This analysis is generated in demo mode "
            "using rule-based heuristics. It is NOT a professional vehicle inspection. "
            "Always consult a certified mechanic for accurate damage assessment."
        ),
        "image_path":          image_path,
        "analysis_timestamp":  datetime.utcnow().isoformat(),
        "detections":          detections,
        "detection_count":     len(detections),
        "overall_severity":    overall_severity,
        "health_impact":       health_impact,
        "total_cost_min":      total_cost_min,
        "total_cost_max":      total_cost_max,
        "recommended_action":  overall_action,
        "image_properties":    props,
    }
    return result


def save_damage_report(user_id, vehicle_id, image_path, analysis_result):
    """Save the damage analysis result to the database."""
    from models import get_db
    db = get_db()
    try:
        db.execute(
            """INSERT INTO damage_reports
               (user_id, vehicle_id, image_path, analysis_result, overall_severity,
                health_impact, estimated_cost_min, estimated_cost_max, is_analyzed)
               VALUES (?,?,?,?,?,?,?,?,1)""",
            (
                user_id,
                vehicle_id,
                image_path,
                json.dumps(analysis_result),
                analysis_result.get("overall_severity", "Unknown"),
                analysis_result.get("health_impact", 0),
                analysis_result.get("total_cost_min", 0),
                analysis_result.get("total_cost_max", 0),
            )
        )
        db.commit()
        return db.execute("SELECT last_insert_rowid()").fetchone()[0]
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to save damage report: {e}")
        raise
    finally:
        db.close()
