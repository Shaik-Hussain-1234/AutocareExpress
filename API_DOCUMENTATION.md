# AutoCare Express – REST API Documentation

## Authentication & Profile (`routes/auth.py`)
- `POST /api/register` – Register Customer, Mechanic, or Seller (strong password + OTP)
- `POST /api/verify-otp` – Verify 6-digit email OTP
- `POST /api/login` – Role-based login with Remember Me
- `POST /api/logout` – Clear session
- `GET /api/me` – Current authenticated user
- `POST /api/forgot-password` / `POST /api/reset-password`
- `GET/PUT /api/profile`, `POST /api/profile/photo`, `POST /api/profile/change-password`
- `GET/POST/DELETE /api/addresses`

## Garage, Vehicles & Private Documents (`routes/garage.py`)
- `GET /api/customer/dashboard`
- `GET/POST /api/vehicles`, `GET/PUT/DELETE /api/vehicles/<vid>`
- `POST /api/vehicles/<vid>/odometer`, `POST /api/vehicles/<vid>/primary`
- `GET /api/vehicles/<vid>/profile`, `GET /api/vehicles/<vid>/maintenance-report/pdf`
- `GET/POST /api/vehicles/<vid>/documents`, `GET /api/documents/<did>/download`, `DELETE /api/documents/<did>`

## AI, ML & Diagnostics (`routes/ai.py`)
- `GET /api/vehicles/<vid>/health` – 12-component health report
- `GET/POST /api/vehicles/<vid>/maintenance`, `POST /api/vehicles/<vid>/predict-ml`
- `GET /api/ml/metrics`, `GET /api/damage/model-info`
- `POST /api/damage/analyze` – YOLOv8 + OpenCV exterior damage inspection
- `POST /api/assistant/chat` – Multilingual RAG assistant (EN/HI/TE)

## Bookings, Mechanic & Towing (`routes/bookings.py`, `routes/mechanic.py`, `routes/towing.py`)
- `GET /api/services`, `GET /api/garages/<gid>/slots`
- `POST /api/bookings`, `GET /api/bookings/my`, `GET /api/bookings/<bid>/stream` (SSE)
- `POST /api/quotations/<qid>/respond`
- `GET /api/mechanic/dashboard`, `POST /api/mechanic/bookings/<bid>/accept|reject|job-card|quotation`, `PUT /api/mechanic/bookings/<bid>/status`
- `GET /api/towing/providers`, `POST /api/towing/requests`, `POST /api/mechanic/towing/<tid>/accept`, `PUT /api/mechanic/towing/<tid>/status`

## Location, Marketplace, Orders & Payments (`routes/social.py`, `routes/marketplace.py`, `routes/orders.py`, `routes/seller.py`, `routes/payments.py`)
- `GET /api/geocode/reverse`, `GET /api/garages`
- `GET /api/parts/categories`, `GET /api/parts`, `GET/POST/PUT/DELETE /api/cart`
- `POST /api/orders`, `GET /api/orders/my`, `POST /api/orders/<oid>/reorder|cancel|returns`
- `GET /api/seller/dashboard`, `POST /api/seller/products`, `POST/PUT /api/seller/orders/<oid>/shipment`
- `POST /api/payments/create-intent`, `POST /api/payments/verify`, `GET /api/invoices/<iid>/pdf`, `GET /api/invoices/verify/<token>`

## Additional endpoints in the continuing update
- GET /api/rewards: authenticated loyalty wallet, earning amounts, tiers and ledger history.
- GET /api/payments/context?entity_type=booking&entity_id=ID: payable amount, reward eligibility, available online providers.
- POST /api/payments/create-intent: accepts method cashfree/razorpay/online/demo and optional redeem_points for eligible final-service invoices; offline disabled by default.
- POST /api/webhooks/cashfree: verify Cashfree signed webhook and provider payment details.
- GET /api/towing/providers?lat=LAT&lng=LNG&radius=25&state=Telangana&external=true: nearby registered dispatch partners, external provider listings, helplines.
- GET /api/roadside/helplines?state=Telangana: verified emergency and highway assistance numbers.
- POST /api/assistant/chat: accepts message, language, optional location and nearby-search followup.
