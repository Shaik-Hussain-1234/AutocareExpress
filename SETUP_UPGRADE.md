# AutoCare Express — premium upgrade and local setup

## Start on Windows
1. Install Python 3.11 if it is not installed. Open the repository folder and run `START_AUTOCARE.bat` (creates a local venv if necessary, installs core dependencies when missing, launches Flask, and opens the browser after the health check).
2. Alternatively, in PowerShell:
   ```powershell
   py -3.11 -m venv venv
   .\venv\Scripts\python.exe -m pip install -r requirements-local.txt
   $env:FLASK_ENV = "development"
   .\venv\Scripts\python.exe app.py
   ```
3. Open http://localhost:5000. The local database and clearly labelled demonstration listings are created automatically. For a clean demo, use a separate local SQLite file. Back up any existing database before migration.

## Run the tests
```powershell
.\venv\Scripts\python.exe -m unittest tests.test_integrations_adapters tests.test_assistant_offline -v
.\venv\Scripts\python.exe -m pytest tests/test_app.py -q
```
The offline transport tests use mocks and never send live SMS/email or use a paid Places API. The GitHub workflow checks the core application and startup; trained damage model weights are not supplied. To use a trained compatible YOLO model, install the optional ultralytics package and use the existing trained-weight configuration. Uncertain image results are reported honestly.

## Configure external services (optional)
Copy .env.example to a local .env (never upload it). For local use set FLASK_ENV=development, SESSION_COOKIE_SECURE=false and PUBLIC_BASE_URL=http://localhost:5000. For production use a unique SECRET_KEY, HTTPS, FLASK_ENV=production, SESSION_COOKIE_SECURE=true and the real HTTPS public URL. Use a deployment secret store for provider credentials.

- **Google Maps:** For an academic prototype, get an eligible no-billing Maps Demo Key at https://developers.google.com/maps/demo-key using a personal Google account. Use it with Places API (New) and Geocoding v4. Google currently limits the demo key to 100 requests per day per supported API; it is not intended for production use. For a production key, use the appropriate billing-enabled project and API restrictions. Set GOOGLE_MAPS_API_KEY only in your local ignored .env or a private environment variable in your hosting dashboard; never commit the actual key. Google listings show available business contact and website details, straight-line distance and attribution, not real-time external prices or inventory. If the key is missing, unsupported or over quota, the app attempts limited OpenStreetMap/Overpass category lookup and offers free outbound Google Maps search links. Missing contact or open status is not fabricated. External businesses are not registered bookable AutoCare partners.
- **Email:** Create or use a project sender email, then verify that sender in Brevo. Set BREVO_API_KEY and MAIL_SENDER for HTTPS transactional mail. Alternatively enter SMTP credentials in MAIL_SERVER, MAIL_PORT, MAIL_USERNAME, MAIL_PASSWORD and MAIL_SENDER for local/SMTP-enabled deployments. Do not use your personal login password. No sender account has been created by the app. Password resets and transactional messages use the configured provider.
- **SMS:** Create a Twilio account, obtain permitted sender credentials, set TWILIO_SID, TWILIO_TOKEN, TWILIO_FROM, and an SMS_ALLOWED_RECIPIENTS comma-separated allowlist of your own test numbers. After provider setup, enable NOTIFICATION_SMS_ENABLED=true. Users must opt in under Account settings. Confirm actual delivery and applicable India sender/template registration with the provider before opening the system to other users. Provider acceptance is not guaranteed delivery. No WhatsApp integration.
- **Assistant:** The built-in English, Hindi and Telugu assistant works with the local knowledge base and the authenticated user's actual records without a paid model. Optional Gemini for general automotive questions requires GEMINI_API_KEY, GEMINI_MODEL (a model available to your account), AI_ASSISTANT_EXTERNAL_ENABLED=true, and per-message consent. Avoid sending personal details to any external model. The assistant is read-only and does not confirm vehicle safety, make payments or place bookings automatically. Signed-in chat history is private and deletable. Voice input depends on browser speech recognition support.

## Demonstrate the upgrade
- Register a customer with a password at least six characters long including uppercase, lowercase, number and special character. Six is the requested minimum; a longer unique password is safer.
- Select GPS, a saved address or manual city/pincode. Browse nearby workshops and spare parts shops. Use a public business phone/website/maps link to obtain an itemised quote, then enter it in the page's temporary comparison table. Compare like-for-like totals.
- Search for published, in-stock part offers in the nearby page. Sort by listed price or distance. Verify OEM number, fitment and extras; demo prices are not real shop quotations.
- Book a registered service partner, then sign into the mechanic account to accept or reject. In-app notification bell updates automatically; external messages are attempted only when enabled and configured. External provider errors do not erase in-app notifications.
- Open the assistant, choose a language and ask for your bookings, service status, orders, invoices, saved vehicles or general vehicle guidance.

### Deploying on Render
Open your web service in the Render Dashboard, choose Environment, add `GOOGLE_MAPS_API_KEY` with your own currently valid key, and save/redeploy. For local development use the ignored .env file. Do not paste a key into a public repo, issue, screenshot, or GitHub Actions log. A disclosed key should be replaced or revoked. Google Demo Keys are for prototypes; use the no-key OpenStreetMap fallback for a public deployment unless your use is permitted under Google's demo terms.
