# AutoCare Express – Database Documentation

## Architecture Overview
- **ORM:** SQLAlchemy 2.x (`models.py`)
- **Total Tables:** 58 normalized relational tables
- **Engines Supported:** PostgreSQL (production) and SQLite (local development)

## Core Table Groups
1. **Identity & Access:** `users`, `password_reset_tokens`, `customer_profiles`, `mechanic_profiles`, `seller_profiles`, `addresses`, `audit_logs`
2. **Workshops & Discovery:** `garages`, `garage_service_prices`, `appointment_slots`, `favorite_garages`
3. **Garage & Maintenance:** `vehicle_specifications`, `vehicles`, `vehicle_documents`, `maintenance_rules`, `maintenance_records`, `vehicle_inspections`, `component_health_records`, `maintenance_predictions`, `damage_detection_reports`
4. **Services & Tracking:** `services`, `service_bookings`, `service_booking_items`, `service_status_history`, `job_cards`, `repair_quotations`, `quotation_items`, `customer_approvals`, `repair_photographs`
5. **Emergency Towing:** `towing_requests`, `towing_status_history`, `towing_location_updates`
6. **Marketplace & Fulfilment:** `product_categories`, `products`, `product_images`, `vehicle_part_compatibility`, `inventory_logs`, `wishlists`, `shopping_carts`, `cart_items`, `coupons`, `orders`, `order_items`, `shipments`, `shipment_events`, `return_requests`, `recently_viewed_products`
7. **Billing & Communication:** `payments`, `refunds`, `invoices`, `invoice_items`, `reviews`, `notifications`, `notification_preferences`, `support_tickets`, `messages`, `warranty_records`, `chatbot_logs`

## Loyalty ledger
reward_transactions stores user_id, booking_id, kind (earn/redeem), signed points, discount and created_at. Unique booking_id/kind enforces one earn and one redeem per booking. The existing users.loyalty_points holds the running balance. Award only when both completed and confirmed paid; redeem with a conditional atomic debit within checkout transaction. Existing balances are preserved, prior services are not retroactively credited.
