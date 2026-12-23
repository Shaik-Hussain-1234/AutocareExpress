"""
ml/train_damage_yolo.py – YOLOv8 Training & Evaluation Script for Vehicle Exterior Damage Detection.

Supported Datasets (YOLO format):
  - CarDD (Car Damage Detection Dataset, Wang et al., IEEE TITS)
  - Roboflow Vehicle Damage Dataset (CC BY 4.0)

Usage:
  python ml/train_damage_yolo.py --data path/to/data.yaml --epochs 50 --imgsz 640
"""

import argparse
import json
import os
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR = os.path.join(BASE_DIR, "models")
os.makedirs(MODEL_DIR, exist_ok=True)


def train_yolo_damage(data_yaml: str, base_weights: str = "yolov8n.pt", epochs: int = 50, imgsz: int = 640):
    from ultralytics import YOLO

    if not os.path.exists(data_yaml):
        raise FileNotFoundError(
            f"Dataset YAML not found at '{data_yaml}'. Download CarDD or Roboflow Vehicle Damage dataset in YOLO format first."
        )

    model = YOLO(base_weights)
    results = model.train(
        data=data_yaml,
        epochs=epochs,
        imgsz=imgsz,
        project=os.path.join(BASE_DIR, "runs"),
        name="car_damage_yolov8",
        exist_ok=True,
    )
    val_metrics = model.val()

    best_pt = os.path.join(BASE_DIR, "runs", "car_damage_yolov8", "weights", "best.pt")
    target_pt = os.path.join(MODEL_DIR, "car_damage_yolov8.pt")
    if os.path.exists(best_pt):
        import shutil
        shutil.copy2(best_pt, target_pt)

    summary = {
        "model_version": "yolov8-car-damage-custom",
        "dataset_yaml": data_yaml,
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        "metrics": {
            "precision": round(float(val_metrics.box.mp), 4),
            "recall": round(float(val_metrics.box.mr), 4),
            "mAP50": round(float(val_metrics.box.map50), 4),
            "mAP50_95": round(float(val_metrics.box.map), 4),
        },
        "limitations": [
            "Detects visible exterior damage only; cannot inspect internal mechanical, chassis, or electrical damage.",
            "Accuracy degrades under poor lighting, heavy glare, motion blur, or extreme viewing angles.",
            "All repair quotations require physical verification by a certified mechanic.",
        ],
    }
    with open(os.path.join(MODEL_DIR, "damage_metrics.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print("Saved trained YOLO weights & evaluation metrics:", summary)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train YOLOv8 Car Damage Detector")
    parser.add_argument("--data", required=True, help="Path to YOLO data.yaml")
    parser.add_argument("--weights", default="yolov8n.pt")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--imgsz", type=int, default=640)
    args = parser.parse_args()
    train_yolo_damage(args.data, args.weights, args.epochs, args.imgsz)
