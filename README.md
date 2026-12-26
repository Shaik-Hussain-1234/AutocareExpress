# AutoCare Express

**Intelligent Vehicle Diagnostics, Predictive Maintenance, Smart Spare Parts and Automotive Service Management System**

Developed by Shaik Hussain Basha · B.Tech CSE · Anurag University · 2027

This is the continuing AutoCare Express Flask project, with its existing customer, mechanic/service centre and spare-parts seller modules. No separate application or admin portal was added.

## Start on Windows

1. Install Python 3.11 from python.org (select Add Python to PATH).
2. Extract this ZIP into a new folder. Back up your existing project, database and private uploads first.
3. Double-click **START_AUTOCARE.bat**. It creates a virtual environment, installs dependencies if necessary, explicitly enables local demo mode, seeds demo accounts and opens the browser.
4. Open http://127.0.0.1:5001/ if the browser does not open automatically. This build deliberately uses port 5001, not older port 5000. Check /health for build autocare-20261226-r3. Stop the previous Flask window before launching; the launcher refuses to silently reopen an existing server.

Alternatively, from Command Prompt in the extracted folder:

```bat
py -3.11 -m venv venv
venv\Scripts\activate
pip install -r requirements-local.txt
set FLASK_ENV=development
set LOCAL_DEMO_MODE=true
set SCHEDULER_ENABLED=true
set ALLOW_OFFLINE_PAYMENTS=false
set PORT=5001
python app.py
```

Local demo accounts (no actual money or third-party notifications are sent by default):

| Role | Email | Password |
| --- | --- | --- |
| Customer | customer.demo@autocare.in | Demo@1234 |
| Mechanic | mech1.demo@autocare.in | Demo@1234 |
| Seller | seller1.demo@autocare.in | Demo@1234 |

Register your own user to exercise a clean workflow. Demo accounts and sample garages/products are for testing only. Do not deploy public demo accounts or reuse their passwords.

## Integrations

Copy `.env.example` to `.env` and fill settings privately. Never commit `.env`, private files, real passwords, API keys, or customer data.

- **Maps:** configure `GOOGLE_MAPS_API_KEY` with Google Places API (New) and Geocoding API v4 access, provider billing/quota, and server-side key restrictions. Select your current location, or type a locality/city/pincode (for example Langar Houz, Hyderabad or Mehdipatnam, Hyderabad); select a radius and business type. Results follow available Google search pages, with source, distance, rating and contact when provided. Google has its own result limits; missing ratings/phone numbers aren't invented. OpenStreetMap lookup is the fallback; external listings can be contacted but only participating AutoCare garages support in-app booking.
- **Payments:** Cashfree hosted checkout is the recommended alternative, with Razorpay retained. Set private sandbox credentials; see PAYMENT_SETUP.md. UPI/card/net banking depend on provider configuration. New cash/COD checkout is disabled by default. Local simulated payment is clearly labelled; no money is transferred.
- **Loyalty rewards:** First paid completed service earns 300 points; later paid completed services earn 200. Redeem one tier at final billing: 500 points = ₹50, 1,000 = ₹100, 2,000 = ₹500, 3,000 = ₹1,000. A customer wallet shows available points, tiers and recent history. Points are not cash withdrawals; discounts are capped to leave ₹1 payable.
- **Nearby service and towing:** Search cities, localities, pincodes and landmarks, with GPS or manual location. Registered partners support bookings/dispatch; external Google/OSM results provide contact and directions, subject to available provider data. The roadside panel offers official emergency/highway numbers. The assistant can answer nearby searches in English, Hindi and Telugu, including asking for the location when necessary.
- **SMS:** in-app notifications persist even when email or SMS is unavailable. For optional SMS, configure Twilio `TWILIO_SID`, `TWILIO_TOKEN`, `TWILIO_FROM`, `NOTIFICATION_SMS_ENABLED=true`; for testing restrict `SMS_ALLOWED_RECIPIENTS` to numbers you control. Opt in from Account > Notification preferences. Provider registration, carrier requirements and verified delivery must be completed before live use. Email can use Brevo or configured SMTP.
- **Diagnostics:** add a vehicle, present odometer, previous service date and previous service odometer. Maintenance model inference uses the included experimental schedule-derived dataset; guidance is not physical diagnostics. OpenCV validates/analyses uploaded images; manual damage estimate and safety questionnaire work. Genuine YOLO damage recognition requires a licensed labeled dataset and trained `ml/models/car_damage_yolov8.pt` weights; no fabricated detections are generated. Optional external assistant requires a configured model/API; local knowledge assistant is available without external AI.
- **Reminders:** local launcher starts one scheduler. On deployed infrastructure, use a single scheduled job running `flask --app app maintenance reminders`, rather than a separate scheduler in each web worker.

## Deployment

A Render configuration, Dockerfile and Procfile are included. The real Flask application requires a Python-capable host; the included ZIP is not itself a deployed website.

- Build: `python -m pip install -r requirements-deploy.txt && python -m pip check && python -m compileall -q app.py routes services`
- Run: `gunicorn app:app --no-control-socket --bind 0.0.0.0:$PORT --workers 1 --timeout 120`
- Health: `/health`
- Set a strong stable SECRET_KEY, FLASK_ENV=production, SESSION_COOKIE_SECURE=true, DATABASE_URL (PostgreSQL), PUBLIC_BASE_URL (the actual HTTPS host), and the optional provider variables above.
- Persistent uploads, database backups, durable rate limiting and monitoring need production configuration. On ephemeral hosts, do not treat local file storage as durable.
- The supplied development demo dataset is not public production inventory. Real organisations need to register, verify and manage actual availability.
- Run migrations and test against a backup before transferring an existing database. No old database is included in this archive. Keep existing data rather than overwriting it if continuing an existing installation.
- Run `python -m pytest -q` to execute the automated tests. See UPGRADE_NOTES.md and TEST_REPORT.md for validation and limitations, DEPLOYMENT_GUIDE.md for GitHub + Render instructions, and PAYMENT_SETUP.md for gateway setup.

