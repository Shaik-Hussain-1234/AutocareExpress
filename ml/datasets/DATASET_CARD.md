# Dataset Documentation & Source Attribution

## 1. Predictive Vehicle Maintenance Dataset (`maintenance_schedule_experimental.csv`)
- **Type:** Experimental schedule-derived training dataset (explicitly labelled experimental — NOT fabricated real-world fleet telemetry).
- **Basis & Attribution:** Constructed strictly from published Indian passenger vehicle OEM periodic maintenance intervals (Maruti Suzuki, Hyundai, Tata Motors, Honda owner manual schedules: 10,000 km / 12-month engine oil, 15,000 km air filter, 30,000–40,000 km brake pads & coolant, 40,000 km / 4-year tyres, 3-year battery, 50,000 km transmission fluid, 80,000 km timing belt) combined with standard operating-condition multipliers (highway vs heavy urban stop-and-go frequency, fuel type, vehicle age, and mechanic inspection flags).
- **Leakage Prevention:** Train/test split (`80% / 20%`, `random_state=42`, stratified on urgency label) is performed **before** scaling/imputation via `sklearn.pipeline.Pipeline` + `ColumnTransformer`.
- **Limitation:** Because this dataset encodes manufacturer maintenance schedules with controlled operating noise rather than proprietary field breakdown telemetry, all ML predictions in the application are transparently flagged as **Experimental Schedule-Trained ML** and paired with the deterministic **Manufacturer Schedule Engine**.

## 2. Car Exterior Damage Detection Dataset Guide (`ml/train_damage_yolo.py`)
- **Recommended Public Datasets (Attribution):**
  1. **CarDD (Car Damage Detection Dataset)** – Wang et al., *IEEE Transactions on Intelligent Transportation Systems*, 4,000+ high-resolution annotated images across dent, scratch, crack, glass shatter, lamp broken, and tire flat.
  2. **Roboflow Vehicle Damage Dataset (CC BY 4.0)** – Multi-class exterior scratch, dent, bumper, headlight, and panel damage annotations in YOLOv8 format.
- **Model Limitations:** Without local GPU training on one of the above datasets (`ml/models/car_damage_yolov8.pt`), the runtime detector refuses to fabricate damage bounding boxes, marks predictions as `is_confident = False` ("Uncertain"), and recommends a certified mechanic inspection.
