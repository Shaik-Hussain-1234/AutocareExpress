import json
import os
import cv2
import numpy as np

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
CUSTOM_WEIGHTS = os.path.join(BASE_DIR, "ml", "models", "car_damage_yolov8.pt")
METRICS_FILE = os.path.join(BASE_DIR, "ml", "models", "damage_metrics.json")

_yolo_damage_model = None


def get_damage_model_info() -> dict:
    info = {
        "cloud_available": bool(os.getenv("OPENAI_API_KEY")),
        "custom_damage_weights_available": os.path.exists(CUSTOM_WEIGHTS),
        "weights_path": "ml/models/car_damage_yolov8.pt",
        "model_name": "YOLOv8 + OpenCV" if os.path.exists(CUSTOM_WEIGHTS) else "OpenCV Pre-Screen (No Custom Weights)",
        "cv_engine": "YOLOv8 + OpenCV",
        "limitations": [
            "Visible exterior assessment only; internal mechanical or chassis damage cannot be detected from photographs.",
            "All repair cost ranges are indicative estimates and MUST be confirmed by a certified mechanic after physical inspection.",
        ],
    }
    if os.path.exists(METRICS_FILE):
        with open(METRICS_FILE, "r", encoding="utf-8") as f:
            info["evaluation"] = json.load(f)
    return info


def analyze_vehicle_damage_image(image_abs_path: str, annotated_abs_path: str, annotated_web_path: str) -> dict:
    img = cv2.imread(image_abs_path)
    if img is None:
        raise ValueError("Unable to decode uploaded image with OpenCV")

    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(np.mean(gray))
    edges = cv2.Canny(gray, 80, 180)
    edge_density = float(np.count_nonzero(edges) / max(1, edges.size))

    os.makedirs(os.path.dirname(annotated_abs_path), exist_ok=True)
    annotated = img.copy()

    if os.path.exists(CUSTOM_WEIGHTS):
        global _yolo_damage_model
        if _yolo_damage_model is None:
            from ultralytics import YOLO
            _yolo_damage_model = YOLO(CUSTOM_WEIGHTS)
        preds = _yolo_damage_model.predict(image_abs_path, conf=0.25, verbose=False)
        detections = []
        cost_min_sum, cost_max_sum = 0, 0
        for r in preds:
            names = r.names
            for box in r.boxes:
                conf = float(box.conf[0])
                cls_id = int(box.cls[0])
                label = str(names.get(cls_id, f"damage_{cls_id}"))
                x1, y1, x2, y2 = [int(v) for v in box.xyxy[0].tolist()]
                cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 0, 255), 2)
                cv2.putText(annotated, f"{label} {conf:.2f}", (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2)
                detections.append({
                    "class": label, "label": label, "confidence": round(conf, 3),
                    "bbox": [x1, y1, x2, y2], "suggested_repair": "Bodyshop inspection & panel repair",
                })
                cost_min_sum += 1500
                cost_max_sum += 4500
        cv2.imwrite(annotated_abs_path, annotated)
        from services.visual_parts import classify
        sev = classify(detections)
        return {
            "model_version": "yolov8-car-damage-v1",
            "is_confident": bool(detections),
            "vehicle_detected": True,
            "annotated_image_path": annotated_web_path,
            "detections": detections,
            "overall_severity": sev,
            "estimated_cost_min": cost_min_sum,
            "estimated_cost_max": cost_max_sum,
            "image_quality": {"width": w, "height": h, "sharpness": round(blur_score, 2), "brightness": round(brightness, 2), "edge_density": round(edge_density, 4)},
            "disclaimer": "All repair quotations must be confirmed by a certified mechanic after physical inspection.",
        }

    # Honest fallback when custom YOLO damage weights are not yet trained
    cv2.putText(annotated, "AutoCare CV Pre-Screen: Custom Damage Weights Not Loaded", (10, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 165, 255), 2)
    cv2.imwrite(annotated_abs_path, annotated)
    return {
        "model_version": "opencv-prescreen-no-custom-damage-weights",
        "is_confident": False,
        "vehicle_detected": None,
        "vehicle_boxes": [],
        "annotated_image_path": annotated_web_path,
        "detections": [],
        "overall_severity": "Uncertain",
        "estimated_cost_min": 0,
        "estimated_cost_max": 0,
        "image_quality": {"width": w, "height": h, "sharpness": round(blur_score, 2), "brightness": round(brightness, 2), "edge_density": round(edge_density, 4)},
        "disclaimer": "Uncertain result: A custom-trained exterior damage YOLO weights file (ml/models/car_damage_yolov8.pt) is not currently loaded, so AutoCare AI will not fabricate bounding boxes or damage types. Please book a professional mechanic inspection or request roadside towing if the vehicle is unsafe to drive.",
    }
