# AutoCare Express – AI & Damage Detection Model Setup

## 1. Predictive Maintenance (`ml/train_maintenance_ml.py`)
- **Dataset:** `ml/datasets/maintenance_schedule_experimental.csv` (documented in `ml/datasets/DATASET_CARD.md`).
- **Trained Artifacts:** `ml/models/maintenance_classifier.joblib` (Random Forest) and `ml/models/maintenance_regressor.joblib` (Gradient Boosting), evaluated in `ml/models/maintenance_metrics.json`.

## 2. Exterior Damage Detection (`ml/train_damage_yolo.py`, `services/damage_cv.py`)
- **Pipeline:** OpenCV image decoding & Laplacian quality pre-screening + YOLOv8 inference (`ml/models/car_damage_yolov8.pt`).
- **Current Status:** Custom car-damage weights (`ml/models/car_damage_yolov8.pt`) are not yet trained on CarDD/custom labeled damage data in this repository. When weights are absent, `services/damage_cv.py` honestly returns `is_confident: false` and `Inspection required for an accurate repair estimate.` rather than fabricating bounding boxes or `₹0–₹0`.
- **How to Activate Custom YOLOv8 Damage Weights:**
  1. Prepare a YOLO-format vehicle damage dataset (e.g., CarDD: scratch, dent, crack, glass shatter, lamp broken, tire flat).
  2. Run `.\venv\Scripts\python.exe ml\train_damage_yolo.py --data path\to\data.yaml --epochs 50`.
  3. Save the resulting `best.pt` to `ml/models/car_damage_yolov8.pt` and restart the server.
