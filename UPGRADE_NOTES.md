# AutoCare Express — Upgrade and verification notes

## What changed
- Kept the original project, roles, Flask routes, model schema, templates, and name; introduced a responsive modern visual system (graphite, teal, clear hierarchy, cards, navigation, and checkout).
- Corrected API data contracts for customer, mechanic, and seller dashboards, including chart fallbacks, service/job cards, store data, and GST category fields.
- Connected actual fitted scikit-learn classifiers/regressor to vehicle maintenance prediction, with an explicit insufficient-data/rule-fallback path and honest limitations. On the included schedule-derived experimental dataset: 2,400 rows, held-out 480 rows, selected gradient-boosting classifier accuracy 91.87%, macro-F1 0.8987. These are not real-world fault-detection metrics.
- Added repair photo and component inspection endpoints, private vehicle-photo storage and validated image re-encoding. New private photos require authenticated ownership or assignment; old installations must migrate existing public uploads separately.
- Fixed booking slot capacity and duplicate protection, quotation validation, stock reservations and cancellations, seller tracking guardrails, rate-limited authenticated routes, stronger passwords, safer redirects, and session controls.
- Updated payment intents, signed callbacks/webhooks, server-verified captured amount/currency, demo labelling, cash/COD pending status, receipt confirmation and invoice PDF. No partial amount can clear a full invoice.
- Google Places pagination, ratings/phone/website where available, repair/parts/showroom filters, map-provider labels, manual and GPS search, OSM fallback. External workshops are not falsely represented as AutoCare partners or given fabricated contact details.
- In-app notifications stored first, mark read/all read, optional Twilio and email with channel preferences, scheduler/CLI reminders. Missing external credentials never invalidate in-app updates.
- Local startup and deploy config retained and updated; no customer database, logs, or private uploads packaged.

## Verified in this environment
- Full automated suite: **25 passed, 3 subtests passed**, 2 warnings (test plugin deprecation and in-memory Flask-Limiter storage). The suite covers login and role access, service/quotation/towing/seller workflows, catalog, assistant, invoices, damage safety checks, provider adapter mocks, model inference, duplicate booking, photo access, cash arrangement and cash receipt confirmation, stock restoration and Razorpay signed webhook mismatch/replay rejection.
- All three dashboard scripts evaluated against the Flask API responses using a JavaScript DOM stub; customer, mechanic and seller rendered without undefined/NaN data. This is not a visual browser test.
- Python compile and JavaScript syntax validation completed. Visual cross-browser/device testing and real provider round-trips remain unverified.

## Live deployment and remaining constraints
- Google Maps billing/key/quota, Razorpay credentials, webhook configuration, optional SMS/email credentials, HTTPS hosting and persistent storage are required for live provider features. The ZIP contains setup instructions, not live secrets or a deployed URL.
- Cards/UPI/net banking are hosted by Razorpay, not collected by this app. Test-mode and local simulation are not real transactions. Offline cash only becomes paid after provider confirmation. Production payouts, automated refunds and end-to-end settlement remain to be operationally configured and audited.
- Real Places results depend on provider coverage and limits. OpenStreetMap can have missing numbers and ratings. External search cannot guarantee every business or in-app booking at unregistered garages.
- Custom YOLO weights and annotated training data are not included. Image processing, user-reported safety assessment and estimates work without them, but automated visual damage classification is not a verified feature. Maintenance model is experimental and should not be used as a roadworthiness certificate.
- Production hardening next steps: load testing, dependency/security review, database migration testing on PostgreSQL, durable rate limits, background-job retry/concurrency, persistent private uploads, backup/restore and provider security reviews. Existing deployment and project reports in the archive describe prior development; this file supersedes their earlier feature/test claims.


## Continuing update — 26 December 2026
This section supersedes the earlier map, checkout, validation, and deployment notes.
- Location discovery was expanded to arbitrary Indian localities/cities/pincodes and highway landmarks, with explicit approximate location labelling. Removed the four-result UI cap and stale workshop selection; radius filters work for garages and towing. Provider result availability is not guaranteed.
- Roadside lists registered dispatch partners separately from external call/directions listings. Official NHAI 1033 highway assistance and 112 emergency service are shown; state selection provides verified Telangana/AP traffic and ambulance contacts where applicable.
- Assistant responds to English, Telugu and Hindi nearby requests with provider-backed names, distance/rating/phone where available, direct map links, and location clarification; offline general assistant and optional external model remain.
- Cashfree had its hosted modal checkout, backend order verification and signed webhooks added. Razorpay retained; online-only is default. Offline cash/COD remains opt-in only. Test modes and mocked tests are not real collections or settlement.
- Loyalty points ledger, customer dashboard wallet, one-time earning, server-authoritative discount and corresponding invoice added. First service 300, later 200; 500/1000/2000/3000 points for INR 50/100/500/1000 discount. Applies to paid, completed service bookings; one tier per later final bill, not bank cashback. Existing balances preserved; no historical automatic backfill; minimum INR 1 remains payable. Pending redemptions require reconciliation rather than unsafe automatic restoration.
- Render blueprint now has tested direct runtime dependency versions, Python 3.12, Gunicorn, startup database and health verification, mandatory production database settings, and clearer guides. A free database expires; durable database, uploads, production monitoring and shared rate limiter still require hosting choices.
- **27 tests and 3 subtests passed, plus JavaScript syntax, Python compile and production-style SQLite smoke test.** See TEST_REPORT.md for limitations.

## Build autocare-20261226-r3 — checkout, customer dashboard and towing fixes
- The user screenshots matched the older build (Razorpay-only checkout and GPS-locked towing dropdown). Local launcher now opens port 5001, checks a build identifier, and refuses to reuse another server. Footer build label, no-store local HTML and versioned JS/CSS help identify the running update.
- Fresh manually resolved pickup takes precedence over earlier GPS. Typed changes clear previous providers and coordinates, Enter/committed change or Find nearby starts the query, and fresh GPS is requested when no saved location exists. Nearby Google/OSM towing results are sorted by independently recomputed straight-line distance; 10 km default, wider searches optional. Registered and external call-only operators remain distinct.
- Online-only local demo checkout provides test UPI/card/net banking choices and explicit confirmation/cancellation, with no real data or charge. Live hosted providers need merchant credentials. Pending actual gateway attempts are not discarded while they can still capture money.
- Customer rewards card redesigned as a responsive wallet with large points balance, progress, reward tiers and activity. Pending totals now reflect actual outstanding attempts, not cancelled bookings/orders or unpaid estimates. Confirmed payments retained separately. Explicit safe cancellation restores a booking's unused reward hold once.
