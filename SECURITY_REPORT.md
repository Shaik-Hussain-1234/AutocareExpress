# AutoCare Express – Security Report

## Implemented Controls
1. **Password Hashing:** `bcrypt` salted hashing (`auth_utils.py`).
2. **Password Policy:** Minimum 8 characters with uppercase, lowercase, digit, and special character enforced both client-side (`register.html`) and server-side (`routes/auth.py`).
3. **Role-Based Access Control (RBAC):** `@role_required("mechanic")` and `@role_required("seller")` decorators; zero admin dashboard or admin routes (`/admin` returns `404`).
4. **Object-Level Authorization:** Every vehicle, document, booking, order, payment, and invoice query scopes by `user_id == session["user_id"]` (or `garage_id` / `seller_id` for providers).
5. **CSRF & Rate Limiting:** `Flask-WTF` `CSRFProtect` + `Flask-Limiter` on registration and login endpoints.
6. **XSS & SQLi Prevention:** `html.escape` sanitization on inputs, `esc()` escaping in frontend JS, and parameterized SQLAlchemy ORM queries.
7. **Private Document Storage:** Vehicle RC, insurance, and PUC files are stored in `private_storage/` and served only via authenticated ownership-checked download endpoints.
8. **HTTP Security Headers:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`.
