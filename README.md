# AutoCare Express

**Tagline:** *Smarter Diagnostics. Seamless Services. Reliable Journeys.*

AutoCare Express is a full-stack, software-only intelligent automotive lifecycle platform built for final-year B.Tech Computer Science and Engineering. It unifies predictive vehicle maintenance, 12-component digital health reporting, YOLOv8 + OpenCV exterior damage assessment, multilingual RAG AI assistance (English, Hindi, Telugu), verified mechanic discovery (Leaflet + OpenStreetMap), emergency roadside towing-to-repair workflows, 19-stage real-time service tracking, and a compatibility-aware spare parts marketplace with 13-stage shipment tracking and QR-verified GST PDF invoices.

## Key Features
- **Strict 3-Role Architecture:** Customer, Mechanic / Service Centre, and Spare Parts Seller (zero admin dashboard or public admin login).
- **My Garage & Private Document Wallet:** Multi-vehicle management, odometer logs, insurance/PUC reminders, and private document storage.
- **12-Component Digital Health & ML Maintenance:** Manufacturer schedules combined with Random Forest & Gradient Boosting models (`ml/train_maintenance_ml.py`).
- **AI Exterior Damage Detection:** OpenCV quality pre-screening + YOLOv8 inference (`services/damage_cv.py`), with honest *Uncertain* fallback when custom weights are absent.
- **AutoCare Assistant:** Multilingual (EN/HI/TE) RAG automotive assistant with strict per-user data isolation.
- **Emergency Roadside & Towing:** GPS-assisted nearby towing provider discovery, live status milestones, and automatic garage inspection booking creation.
- **Spare Parts Marketplace & Seller Portal:** Vehicle-part compatibility engine, category-wise GST, Razorpay Test Mode verification, Shiprocket/seller-managed 13-stage shipment tracking, and ReportLab PDF invoices.

## Quick Local Setup (Windows PowerShell)
```powershell
cd autocare_express
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe scripts\seed_and_migrate.py
.\venv\Scripts\python.exe app.py
```
Open `http://localhost:5000` in your browser.

## Running Automated Tests
```powershell
.\venv\Scripts\pytest.exe -v
```

## Cloud Deployment (Render / Docker + PostgreSQL)
1. Copy `.env.example` to `.env` and configure `SECRET_KEY`, `DATABASE_URL` (PostgreSQL), and optional sandbox keys (`RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `GEMINI_API_KEY`, `MAIL_*`, `SHIPROCKET_*`).
2. Build & run via Docker:
```bash
docker build -t autocare-express .
docker run -p 5000:5000 --env-file .env autocare-express
```
Or deploy directly using `Procfile` (`gunicorn app:app`).

## Academic Documentation
See [`PROJECT_DOCUMENTATION.md`](PROJECT_DOCUMENTATION.md) for the full B.Tech CSE Major Project report (Abstract, Architecture, Mermaid UML/ER/Statechart diagrams, AI/ML Methodology, Test Cases, and References) and [`PROJECT_PROGRESS.md`](PROJECT_PROGRESS.md) for the phase-by-phase development log.
