# AutoCare Express – AI & Machine Learning Report

## 1. Predictive Maintenance (`services/maintenance_engine.py`, `ml/train_maintenance_ml.py`)
- **Dataset:** `ml/datasets/maintenance_schedule_experimental.csv` (documented in `ml/datasets/DATASET_CARD.md`).
- **Models:** Random Forest Classifier (`maintenance_classifier.joblib`) and Gradient Boosting Regressor (`maintenance_regressor.joblib`), evaluated in `ml/models/maintenance_metrics.json`.
- **Hybrid Explainability:** Combines manufacturer intervals (10,000 km / 365 days) with recorded service history and mechanic inspection findings to produce 12-component statuses and a 0–100 health score.

## 2. Exterior Damage Detection (`services/damage_cv.py`, `ml/train_damage_yolo.py`)
- **Pipeline:** OpenCV image decoding, Laplacian sharpness and brightness quality checks, and YOLOv8 inference (`ml/models/car_damage_yolov8.pt`).
- **Honest Uncertainty Handling:** When custom damage weights are not loaded, the system explicitly returns `Uncertain` (`is_confident: false`) and recommends a certified mechanic inspection rather than fabricating bounding boxes.

## 3. Multilingual AutoCare Assistant (`services/assistant_service.py`)
- **Languages:** English, Hindi, and Telugu.
- **Safety & Grounding:** Provides immediate safety pull-over alerts for overheating, fuel leaks, or brake failure, and grounds responses in the authenticated user's vehicles, bookings, and orders.
