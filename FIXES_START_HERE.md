# AutoCare Express — latest checkout, towing and dashboard fix

Extract this ZIP into Downloads\AutoCareExpress_Fixed. Back up old project data first. Stop any older server window with Ctrl+C.
In Windows CMD:
    cd /d "%USERPROFILE%\Downloads\AutoCareExpress_Fixed"
    dir /b
    START_AUTOCARE.bat
Open http://localhost:5001 (not port 5000). Open http://localhost:5001/health to verify build autocare-20261226-r3. Footer shows that same build. If running the same port already, close the prior server rather than accidentally reusing it.

Demo customer: customer.demo@autocare.in / Demo@1234.
New local demo provides UPI, debit/credit card and net banking simulation, with explicit confirmation/cancel; no actual money or card data. For real payment, configure Cashfree or Razorpay in .env per PAYMENT_SETUP.md. Local launcher disables offline payments.
Try Roadside > enter Uppal, Hyderabad > press Enter or Find nearby. Search from newly resolved address rather than a prior GPS position. Default radius 10 km; results show straight-line distances plus contact/directions when available. Both registered partners and real external map listings are shown separately. Configure GOOGLE_MAPS_API_KEY privately for Google Places and Geocoding; OSM fallback coverage may be sparse.
Dashboard rewards balance, reward tiers, payment history and pending totals are now clearly shown. Cancel local checkout before confirmation: pending returns to zero if no other active attempts; order/booking remains unpaid until paid or cancelled separately. Unresolved genuine online gateway attempts require confirmation/reconciliation and cannot simply be marked cancelled.

If preserving your old local data, back up both folders and copy the old autocare.db and private_storage into the new extracted folder before first launch. Do not copy an old venv or replace the new source code. If you need Google/payment secrets, copy only the required settings privately to .env. Do not commit these, databases or uploads to GitHub. Deployment guide remains included.
