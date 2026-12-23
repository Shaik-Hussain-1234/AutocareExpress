# AutoCare Express – Merchant Payment & Razorpay Route Setup

## Environment Variables (`.env`)
```env
RAZORPAY_KEY_ID=
RAZORPAY_KEY_SECRET=
RAZORPAY_WEBHOOK_SECRET=
PAYMENT_MODE=test
```

## Architecture
- **Customer Payment (`Payment.status`):** Tracks `created` -> `paid` / `failed` verified via HMAC-SHA256 signature (`verify_razorpay_signature`) when `RAZORPAY_KEY_SECRET` is configured, or explicit sandbox test mode when keys are absent.
- **Merchant Attribution (`Payment.merchant_user_id`):** Resolved strictly on the server from the order's `seller_id` or booking/towing `garage.owner_user_id` — never trusted from browser input.
- **Merchant Transfer & Bank Settlement (`Payment.transfer_status`, `Payment.settlement_status`):** Kept separate from customer payment status. Sellers and mechanics link their Razorpay Route account ID via `/api/seller/payments/onboarding` (and view settlements at `/api/seller/payments/settlements`). Live Razorpay Route transfers require an active Razorpay Route account and KYC approval.
