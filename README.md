# AutoCare Express

### Intelligent Vehicle Diagnostics, Predictive Maintenance, Smart Spare Parts and Automotive Service Management System

**Tagline:** *Intelligent Care. Effortless Mobility.*

---

**Developed by:** Shaik Hussain Basha  
**Programme:** B.Tech Computer Science and Engineering  
**University:** Anurag University  
**Graduation Year:** 2027

---

## Project Overview
AutoCare Express is a full-stack, software-only automotive lifecycle platform built with Python Flask, SQLAlchemy, Bootstrap 5, Leaflet/OpenStreetMap, Scikit-Learn, OpenCV, YOLOv8, ReportLab, and Razorpay Test Mode. It unifies three role-specific portals (**Customer**, **Mechanic / Service Centre**, and **Spare Parts Seller**) without an admin dashboard.

## Key Features
- **Three-Role Authentication:** Direct registration & login without mandatory OTP, strong password policy (8+ chars, uppercase, lowercase, number, special char), single-use expiring password reset links, bcrypt hashing, CSRF protection, and rate limiting.
- **Location-First Discovery:** Browser Geolocation API + Nominatim reverse geocoding + manual city/pincode entry + Overpass external workshop/showroom lookup + Haversine distance sorting on Leaflet/OpenStreetMap.
- **Indian Vehicle Catalogue & My Garage:** 137 vehicle specifications across 30+ Indian-market manufacturers (including EVs & hybrids), cascading vehicle selector, EV-specific compatibility exclusions, 12-component health report, and private document wallet.
- **7-Step Service Booking & 19-Stage Live Tracking:** 4 detailed service packages (Basic, Standard, Comprehensive, Premium) with expandable inclusions, 23 individual/EV services, slot conflict prevention, digital job cards, customer-approved quotations, and Server-Sent Events (SSE) tracking.
- **Shop-First Spare Parts Marketplace:** 8 demonstration shops and 140 sample SKUs across 25 categories, dedicated shop storefronts, single-shop cart conflict protection, 13-stage shipment tracking, and return/replacement workflows.
- **AI Diagnostics & Safety Assessment:**
  - *Predictive Maintenance:* Random Forest & Gradient Boosting models (`ml/train_maintenance_ml.py`) paired with manufacturer schedule rules.
  - *Exterior Damage Assessment:* OpenCV pre-screening + YOLOv8 pipeline (`services/damage_cv.py`) + 7-indicator Post-Accident Safety Check (`RED`/`AMBER`/`GREEN`) + catalog-backed repair cost estimation + downloadable PDF report. *(Note: Custom `car_damage_yolov8.pt` weights are not yet trained; the system honestly reports `Uncertain` rather than fabricating bounding boxes.)*
  - *Multilingual Assistant:* English, Hindi, and Telugu RAG assistant grounded in authenticated user data.
- **Payments & PDF Invoices:** Razorpay Standard Checkout (test mode) + offline COD/Pay at Garage, server-side signature verification, merchant attribution, and ReportLab Unicode (`₹`) A4 PDF invoices (both paid tax invoices and unpaid pro-forma summaries).

## Technology Stack
- **Backend:** Python 3.11, Flask 3.1, SQLAlchemy 2.x, Flask-Migrate, Flask-WTF, Flask-Limiter, Gunicorn
- **Database:** PostgreSQL (production via `DATABASE_URL`) / SQLite (local development)
- **Frontend:** HTML5, CSS3 (Titanium Edition), Vanilla JS, Bootstrap 5.3, Leaflet.js, Lucide & FontAwesome icons
- **AI / ML / CV:** Scikit-Learn, Pandas, NumPy, Joblib, OpenCV (`opencv-python-headless`), Ultralytics YOLOv8
- **Payments & PDF:** Razorpay Python SDK, ReportLab

## Local Setup & Execution (Windows PowerShell)
```powershell
cd "C:\Users\SHAIK HUSSAIN\Downloads\autocare_express\autocare_express"
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe scripts\seed_and_migrate.py --demo
.\venv\Scripts\python.exe app.py
```
Or double-click `START_AUTOCARE.bat` to launch and open `http://localhost:5000`.

## Running Automated Tests
```powershell
.\venv\Scripts\python.exe -m pip check
.\venv\Scripts\python.exe -m pytest -v
```
Or double-click `RUN_TESTS.bat`.

## Deployment (Render + PostgreSQL)
Configured via `render.yaml`, `Dockerfile`, and `Procfile`:
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --timeout 120`
- **Health Check:** `/health`

## Known Limitations & Future Enhancements
- Custom YOLOv8 car-damage weights (`ml/models/car_damage_yolov8.pt`) require training on a labeled dataset such as CarDD (`AI_MODEL_SETUP.md`).
- Live Razorpay Route transfers, Shiprocket courier sync, and SMTP email delivery require active external credentials in `.env`.
