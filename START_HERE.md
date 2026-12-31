# AutoCare Express • December 2026 fixes

## Run locally on Windows

Extract the ZIP, open Command Prompt in the folder containing app.py, and run

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements-local.txt
python -m flask --app app run
```

Open http://127.0.0.1:5000/register. Use separate email addresses for the three accounts. Sign out between roles or use separate browser profiles. Keep your existing database, private uploads and .env when updating an installation.

## Check the complete booking flow

1. Select Mechanic / Garage. Enter the workshop details and use GPS while at the workshop, or enter the workshop latitude and longitude. Without coordinates the garage cannot appear in a distance search.
2. Register a Parts Seller with the shop location. A store appears before its first product is published. Use the seller dashboard to add inventory.
3. As a vehicle owner, set your location. Open Services, enter the registration, choose a service and select a workshop in Step 4. Increase the radius up to 50 km if necessary. Choose a future date and an available time in India. Submit the request and check tracking. The mechanic must accept it.
4. Each participating workshop has four default daily time slots with three places each. This is an AutoCare calendar. It does not synchronise with an external calendar. External listings offer direct enquiry by phone or Maps only.
5. For shops, clear Delivery, Pickup and Verified to include external listings. Provider coverage varies. Enable Google Places API (New) and Geocoding API for GOOGLE_MAPS_API_KEY. The app can fall back to OpenStreetMap. Results are not exhaustive.

## Photo analysis

Set OPENAI_API_KEY on the server and restart. The optional cloud feature incurs API usage charges. Enable the checkbox on Diagnostics for each submission to send resized photos to OpenAI. Remove identifying details first. The default model is gpt-4.1-mini. Without a key or separately trained YOLO weights, only local image screening and owner reports are available. No trained damage weights are bundled.

Inspect the numbered suggestions and check suspected oil or coolant leaks separately. A serious reported hazard overrides all images in a submission. A photograph cannot establish roadworthiness. Check with a qualified mechanic before driving when uncertain.

## Update the existing Render service

Back up your project and database. Copy the changed files listed in CHANGED_FILES.txt into the same paths in your repository. Keep secrets out of Git. Push only when ready to deploy. Existing auto-deploy settings may start a build immediately.

Keep your existing SECRET_KEY and persistent PostgreSQL DATABASE_URL. Set FLASK_ENV=production, SESSION_COOKIE_SECURE=true and LOCAL_DEMO_MODE=false. Add the provider keys above under Environment. To retain private photos across restarts, mount persistent storage and set PRIVATE_STORAGE_DIR to its absolute path. Keep payment mode in test until separately configured.

Use the build and start commands from render.yaml. Check /health and repeat the three-role test. The included Blueprint retains free hosting to avoid automatically selecting paid resources. To remove the idle wake-up page, select paid always-on compute for the existing web service in Render. If using Blueprint sync, update its web plan to match before syncing. See https://render.com/articles/do-render-apps-sleep-or-have-cold-starts

## Merchant payments and Maps update

This ZIP contains all earlier fixes. Use CHANGED_FILES.txt to update an existing checkout. Back up PostgreSQL first. The Flask startup creates a new merchant_upi table via db.create_all(). No test accounts or databases are included.

1. In Render Environment set ALLOW_OFFLINE_PAYMENTS=true for cash on delivery and pay at garage. Existing environment overrides take precedence. Single-seller orders support COD and direct UPI. Use separate orders for different sellers. Confirm cash from the business dashboard only after actual receipt at fulfilment.
2. Sign in as a seller or mechanic. Open Payments & Google Maps on the dashboard. Enter the registered payee name and merchant UPI ID from your bank app. Use the current AutoCare password to save. The app checks format only. Review the recipient in the bank app before sharing. No bank login, PIN, OTP or account number is required.
3. Choose GPS at the business or look up the address. Check the Google Maps pin and save the public coordinates. Configure GOOGLE_MAPS_API_KEY for Google Places and address lookup. Map links and manual coordinates also work without the key. Customers can check delivery addresses. Sellers get directions for paid or COD deliveries. Mechanics get directions for pickups and towing.
4. Default PAYMENT_MODE=test prevents real UPI QR display. Test hosted checkout using sandbox credentials. Enable PAYMENT_MODE=live only when ready to take real money, with LOCAL_DEMO_MODE=false and any configured hosted provider credentials switched to live. Confirm payment acceptance and QR compatibility with your bank or PSP before inviting customers. The direct QR sends money to the saved merchant UPI ID. Hosted Cashfree/Razorpay checkout uses the configured platform merchant account. No automatic split payouts are implemented.
5. At checkout choose Scan & pay the business. The QR includes the server-calculated amount and payment reference. A UPI app link is provided for phones. Check the recipient and amount. A pending direct request blocks switching payment method until resolved. The merchant should verify the exact credit independently in their bank account, then enter the bank reference under UPI receipts to check. Confirmation records payment and issues the invoice. If no transfer occurred, confirm this with the customer before closing the request unpaid. Never ask for another transfer while a payment is unresolved.
6. A downloaded counter QR is separate from online orders and has no fixed amount or automatic reconciliation. Hosted checkout retains gateway verification. Direct UPI has no bank callback or automatic refunds. The user chooses their bank account inside the UPI app.

Local verification covered QR decoding and payee/amount checks, permissions, repeat requests, merchant confirmation, invoice creation and Maps link generation. No live bank transfer or live Google API request was made.
