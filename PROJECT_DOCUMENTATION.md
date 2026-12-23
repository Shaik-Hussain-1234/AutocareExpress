# AutoCare Express – Final-Year B.Tech CSE Major Project Documentation

**Project Title:** AutoCare Express – Intelligent Vehicle Maintenance, Diagnostics, Roadside Towing & Spare Parts Platform  
**Tagline:** *Smarter Diagnostics. Seamless Services. Reliable Journeys.*  
**Architecture:** Software-Only Full-Stack Web Application (Flask, SQLAlchemy, PostgreSQL/SQLite, Scikit-Learn, YOLOv8 + OpenCV, Leaflet/OpenStreetMap, ReportLab)

---

## 1. Abstract
AutoCare Express is an integrated, software-only automotive lifecycle management platform designed to unify predictive vehicle maintenance, 12-component digital vehicle health reporting, computer-vision exterior damage assessment, multilingual conversational AI assistance, verified garage discovery, emergency roadside towing, 19-stage real-time service tracking, and a compatibility-aware spare parts e-commerce marketplace. Built with a strict three-role architecture (**Customer**, **Mechanic / Service Centre**, **Spare Parts Seller**) and zero public admin login, the platform replaces fragmented manual garage visits and unverified parts purchases with transparent, database-backed workflows, digital job cards, customer-approved quotations, and QR-verified GST PDF invoices.

---

## 2. Introduction & Problem Statement
### 2.1 Existing System & Limitations
The baseline AutoCare Express prototype was a single-file monolithic Flask application (`app.py`, 1,780 lines) using raw `sqlite3` queries. Key limitations identified during the baseline audit included:
1. **Missing UI Modules:** Several routes referenced non-existent templates (`dashboard.html`, `vehicles.html`, `maintenance.html`, `damage_analyzer.html`, `service_centers.html`, `404.html`).
2. **Unauthorized Admin Coupling:** Included an `admin.html` template and hardcoded admin credentials, violating the three-role operational model.
3. **Simulated AI/ML:** `damage_detection.py` used seeded random choices, `maintenance.py` lacked trained ML models or evaluation metrics, and `utils.py` relied on static keyword matching.
4. **Incomplete Multi-Role Workflows:** No Mechanic/Service Centre dashboard, no Spare Parts Seller dashboard, no Emergency Towing-to-Repair pipeline, no Digital Job Cards, no Compatibility Engine, and no Private Document Wallet.
5. **Security & Financial Gaps:** Frontend/backend GST mismatch, missing CSRF protection, unauthenticated tracking PII exposure, missing stock validation in cart updates, and lack of appointment slot conflict prevention.

### 2.2 Proposed System & Original Technical Contributions
Transforming the baseline into a production-oriented engineering system, the following original technical contributions were implemented:
- **Normalized 58-Table Relational Schema (`models.py`):** Upgraded from raw SQLite to SQLAlchemy ORM supporting PostgreSQL (Supabase/Render) and SQLite development, with foreign keys, unique constraints, and audit logs.
- **Strict 3-Role RBAC (`auth_utils.py`, `routes/auth.py`):** Customer, Mechanic/Service Centre, and Spare Parts Seller roles with bcrypt hashing, OTP verification, session security, CSRF protection, rate limiting, and cross-user ownership checks.
- **12-Component Digital Vehicle Health & ML Maintenance (`services/maintenance_engine.py`, `ml/train_maintenance_ml.py`):** Combines manufacturer maintenance schedules with Random Forest and Gradient Boosting models evaluated against a rule-based baseline.
- **Honest Computer Vision Damage Analysis (`services/damage_cv.py`):** Uses OpenCV image quality pre-screening and YOLOv8 inference; explicitly reports an *Uncertain* result and recommends professional inspection rather than fabricating bounding boxes when custom weights are absent.
- **Multilingual RAG Automotive Assistant (`services/assistant_service.py`):** Supports English, Hindi, and Telugu using verified automotive knowledge (`ml/rag_kb/automotive_kb.json`) and authenticated user context without leaking other users' data.
- **End-to-End Towing-to-Repair & 19-Stage Service Tracking (`routes/towing.py`, `routes/bookings.py`, `routes/mechanic.py`):** Links roadside towing requests directly to garage inspection bookings, digital job cards, and customer-approved repair quotations with Server-Sent Events (SSE) updates.
- **Compatibility-Aware Marketplace & 13-Stage Shipment Tracking (`routes/marketplace.py`, `routes/seller.py`, `routes/orders.py`):** Verifies vehicle-to-part fitment, enforces stock validation, supports category-wise GST, Razorpay test mode verification, and generates QR-verified PDF invoices (`services/pdf_service.py`).

---

## 3. System Requirements
### 3.1 Software Requirements
- **Backend:** Python 3.11+, Flask 3.1+, SQLAlchemy 2.x, Flask-Migrate, Flask-WTF, Flask-Limiter, APScheduler
- **Database:** PostgreSQL 15+ (production) / SQLite 3 (local development)
- **AI / ML / CV:** Scikit-Learn, Pandas, NumPy, Joblib, OpenCV (`opencv-python-headless`), Ultralytics YOLOv8
- **Frontend:** HTML5, CSS3, Bootstrap 5.3, Vanilla ES6+, Chart.js, Leaflet + OpenStreetMap
- **PDF & Payments:** ReportLab, `qrcode`, Razorpay Python SDK (Test Mode)
- **Testing & Deployment:** Pytest, Gunicorn, Docker

### 3.2 Hardware Requirements (Deployment & Local Execution)
- **Client:** Any modern web browser (Desktop/Mobile) with optional GPS & Camera permissions.
- **Server:** 2 vCPU, 2–4 GB RAM (for OpenCV/YOLO & Scikit-Learn inference), 10 GB persistent storage.

---

## 4. System Architecture & UML Diagrams

### 4.1 High-Level System Architecture
```mermaid
flowchart TB
    subgraph Client["Browser / PWA Client (HTML5, Bootstrap 5, Leaflet, Chart.js)"]
        UI_C["Customer Portal"]
        UI_M["Mechanic / Garage Portal"]
        UI_S["Spare Parts Seller Portal"]
    end

    subgraph Flask["Flask Application Server (Blueprints + CSRF + Limiter)"]
        AUTH["Auth & RBAC"]
        GAR["Garage & Document Wallet"]
        BOOK["Booking & 19-Stage SSE Tracking"]
        TOW["Emergency Towing"]
        MKT["Marketplace & Compatibility"]
        AI["AI/ML & CV Engine"]
        PAY["Payments & PDF Invoices"]
    end

    subgraph Data["Persistence & External Services"]
        DB[("PostgreSQL / SQLite (58 Tables)")]
        PRIV[("Private Document Storage")]
        EXT["Razorpay Test / Shiprocket / SMTP / Gemini or Ollama"]
    end

    Client --> Flask
    Flask --> DB
    GAR --> PRIV
    PAY --> EXT
    AI --> EXT
```

### 4.2 Entity-Relationship Overview
```mermaid
erDiagram
    USERS ||--o{ VEHICLES : owns
    USERS ||--o{ SERVICE_BOOKINGS : places
    USERS ||--o{ ORDERS : places
    USERS ||--o{ TOWING_REQUESTS : requests
    GARAGES ||--o{ SERVICE_BOOKINGS : fulfills
    GARAGES ||--o{ TOWING_REQUESTS : accepts
    VEHICLES ||--o{ VEHICLE_DOCUMENTS : stores
    VEHICLES ||--o{ MAINTENANCE_RECORDS : logs
    VEHICLES ||--o{ DAMAGE_DETECTION_REPORTS : analyzes
    SERVICE_BOOKINGS ||--o| JOB_CARDS : has
    SERVICE_BOOKINGS ||--o{ REPAIR_QUOTATIONS : generates
    ORDERS ||--o{ ORDER_ITEMS : contains
    ORDERS ||--o{ SHIPMENTS : tracked_by
    PRODUCTS ||--o{ VEHICLE_PART_COMPATIBILITY : fits
```

### 4.3 Service Booking & Towing Statechart
```mermaid
stateDiagram-v2
    [*] --> RequestSubmitted
    RequestSubmitted --> AwaitingAcceptance
    AwaitingAcceptance --> TowingAccepted
    TowingAccepted --> TowDispatched
    TowDispatched --> ArrivedAtPickup
    ArrivedAtPickup --> VehicleCollected
    VehicleCollected --> InTransitToGarage
    InTransitToGarage --> DeliveredToGarage
    DeliveredToGarage --> InspectionStarted : Linked Booking Created
    InspectionStarted --> QuotationGenerated
    QuotationGenerated --> AwaitingCustomerApproval
    AwaitingCustomerApproval --> RepairApproved
    RepairApproved --> RepairInProgress
    RepairInProgress --> ServiceCompleted
    ServiceCompleted --> [*]
```

---

## 5. AI/ML Methodology & Evaluation
- **Predictive Maintenance (`ml/train_maintenance_ml.py`):**
  - **Dataset:** `ml/datasets/maintenance_schedule_experimental.csv` (documented in `ml/datasets/DATASET_CARD.md`).
  - **Algorithms:** Random Forest Classifier & Gradient Boosting Regressor compared against a deterministic manufacturer-schedule baseline using train/test splitting without data leakage.
  - **Saved Artifacts:** `ml/models/maintenance_classifier.joblib`, `ml/models/maintenance_regressor.joblib`, `ml/models/maintenance_metrics.json`.
- **Exterior Damage Detection (`services/damage_cv.py`):**
  - **Pipeline:** OpenCV image decoding, Laplacian sharpness & brightness quality check, YOLOv8 inference (`ml/models/car_damage_yolov8.pt` when trained via `ml/train_damage_yolo.py`), and honest *Uncertain* fallback when custom weights are not loaded.

---

## 6. Verification & Automated Test Results
Automated end-to-end tests are maintained in `tests/test_app.py` and executed via `pytest -v`. Every test runs against an isolated temporary SQLite database with seeded reference catalogs and demo providers, verifying:
- Health check & zero-admin enforcement (`/admin` returns 404; `admin` registration rejected).
- Strict RBAC & cross-user isolation across Customer, Mechanic, and Seller roles.
- **Workflow A:** Vehicle registration → 12-component health report → ML prediction → Booking → Mechanic acceptance → Job card → Quotation → Customer approval → Payment verification → PDF invoice.
- **Workflow B:** OpenCV/YOLO damage analysis → Emergency towing request → Mechanic acceptance & delivery to garage.
- **Workflow C:** Spare parts search → Stock validation → Cart → Order → Payment verification → PDF invoice → Multilingual AI assistant.

---

## 7. Genuine References
1. Flask Documentation – Pallets Projects: https://flask.palletsprojects.com/
2. SQLAlchemy 2.0 ORM Documentation: https://docs.sqlalchemy.org/
3. Scikit-Learn User Guide (Ensemble Methods & Model Evaluation): https://scikit-learn.org/stable/
4. Ultralytics YOLOv8 Documentation: https://docs.ultralytics.com/
5. OpenCV Computer Vision Library Documentation: https://docs.opencv.org/
6. Leaflet Interactive Maps & OpenStreetMap: https://leafletjs.com/
7. ReportLab PDF Generation User Guide: https://www.reportlab.com/docs/reportlab-userguide.pdf
8. OWASP Web Security Testing Guide: https://owasp.org/www-project-web-security-testing-guide/
