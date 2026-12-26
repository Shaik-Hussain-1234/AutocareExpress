# Online payments — Cashfree or Razorpay

This continuing version defaults to online-only payments. Cashfree is the recommended alternative if Razorpay onboarding or checkout is blocking your project. Both require a merchant account, provider-approved domain, and correctly matched credentials. In-app booking, towing and marketplace checkout use the same server-authoritative payment/invoice system.

## Cashfree (recommended for your sandbox demo)
1. Create a merchant account at https://www.cashfree.com/ and open Payment Gateway test/sandbox credentials.
2. In local `.env` or Render Environment, set privately:
   ```dotenv
   PAYMENT_MODE=test
   PAYMENT_GATEWAY=cashfree
   CASHFREE_APP_ID=your_sandbox_app_id
   CASHFREE_SECRET_KEY=your_sandbox_secret
   ALLOW_OFFLINE_PAYMENTS=false
   PUBLIC_BASE_URL=https://YOUR-ACTUAL-HOST.onrender.com
   ```
3. Configure your approved HTTPS website domain in the provider dashboard. Configure a payment-success webhook to `https://YOUR-ACTUAL-HOST.onrender.com/api/webhooks/cashfree`. The server verifies the raw body signature, then fetches the provider order and successful payment and checks amount/currency.
4. Create a booking, towing request or cart order; open checkout and use a Cashfree sandbox method. Verify the correct amount, invoice and actual provider status. Retry a pending attempt instead of creating new orders.
5. When merchant onboarding, policies, settlement, refunds, reconciliation and live testing are ready, switch **both** the mode and credentials to live. Never reuse sandbox credentials in production mode.
Official documentation: https://www.cashfree.com/docs/payments/online/web/checkout ; https://www.cashfree.com/docs/payments/online/webhooks

## Razorpay (retained)
Set `PAYMENT_GATEWAY=razorpay`, `PAYMENT_MODE=test`, `RAZORPAY_KEY_ID=rzp_test_...`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`. Configure `/api/webhooks/razorpay` for payment.captured/order.paid. See https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/.
With `PAYMENT_GATEWAY=auto`, Cashfree is preferred when configured, otherwise Razorpay. Both hosted methods can support UPI, card and net banking where the provider enables them. Do not collect card details inside this application.

## Loyalty
A confirmed paid and completed service earns 300 points for the first eligible booking and 200 thereafter. Redeem one tier at final billing: 500 = INR 50, 1000 = INR 100, 2000 = INR 500, 3000 = INR 1000. A reward reduces the server-calculated invoice, not a bank cashback balance. The discount is capped to leave INR 1 payable; the selected points are consumed. A reservation is retained for retry while checkout is pending; unresolved/expired payments require reconciliation before any reversal. Demo/test-mode payments only earn academic points in local demo or tests, not publicly deployed mode. Existing balances are preserved; previous bookings are not awarded retroactively.

Local demo payment explicitly simulates payment (zero real money). Production never falls back to simulated payment. Test/live gateway keys and approved domains are NOT supplied with this project. Automated provider tests mock API responses; they do not demonstrate successful real payment, settlement, refunds or multi-vendor payouts. The old offline flow can be explicitly re-enabled by `ALLOW_OFFLINE_PAYMENTS=true`, but it is disabled by default at the user's request.

## Local checkout cancellation and dashboard
Build autocare-20261226-r3 selects a labelled online simulation if neither provider is configured and local demo mode is active. Choose UPI, card or net banking simulation; then confirm or cancel from the on-page test panel. No real credentials or money are collected. Production cannot use the simulation.
Cancel payment from checkout to cancel a local demo/offline attempt without cancelling the underlying booking/order. Unused reward reservations are restored once. Previous confirmed payments remain; pending totals include only active payment attempts and never cancelled references or unpaid estimates. Unpaid bookings and orders remain visible in tracking. A genuine online provider attempt cannot be discarded until its status is reconciled; contact support if a gateway remains pending. No automatic real refunds are made.
