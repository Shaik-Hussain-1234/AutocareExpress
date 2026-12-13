# 🚗 AutoCare Express

A full-stack car service web application built with Flask, SQLite, and Vanilla JS.

---

## 📋 Features

- ✅ User registration with OTP email verification
- ✅ Secure login (bcrypt, session-based)
- ✅ Password reset via OTP
- ✅ Car service booking with unique tracking codes
- ✅ Real-time status tracking (5-stage pipeline)
- ✅ Smart service recommendations by mileage
- ✅ Spare parts marketplace with search, filter, pagination
- ✅ Shopping cart (add, update, remove)
- ✅ Payment simulation (Card / UPI)
- ✅ PDF invoice download
- ✅ Order management
- ✅ Reviews & ratings system
- ✅ Keyword-based chatbot
- ✅ Notification system
- ✅ Nearby mechanics locator
- ✅ Admin dashboard (bookings, parts CRUD, orders, users, reviews)
- ✅ Analytics dashboard with visual charts
- ✅ CSV export for bookings, orders, users
- ✅ File upload for part images
- ✅ Logging (rotating log files)
- ✅ Input validation & SQL injection protection
- ✅ Role-based access control (user / admin)
- ✅ Mobile-first responsive UI
- ✅ Gunicorn-ready for production

---

## 🛠️ Tech Stack

| Layer     | Technology        |
|-----------|------------------|
| Backend   | Python 3.10+ / Flask 3.x |
| Database  | SQLite (WAL mode, indexed) |
| Frontend  | HTML5, CSS3, Vanilla JS |
| PDF       | ReportLab |
| Auth      | bcrypt + Flask sessions |
| Production| Gunicorn |

---

## 🚀 Quick Start (Local)

### 1. Clone / Extract project

```bash
cd autocare_express
```

### 2. Create virtual environment

```bash
python -m venv venv
source venv/bin/activate        # Linux / macOS
venv\Scripts\activate           # Windows
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment

Edit `.env` file:

```env
SECRET_KEY=your-very-secure-random-key-here
DEBUG=True
DATABASE_URL=sqlite:///database.db
```

### 5. Run development server

```bash
python app.py
```

Visit: **http://localhost:5000**

### 6. Admin login (default credentials)

```
Email:    admin@autocare.com
Password: Admin@1234
```

---

## 🧪 Running Tests

```bash
pip install pytest
python -m pytest tests/test_app.py -v
```

---

## 🌐 Production Deployment

### With Gunicorn

```bash
gunicorn -w 4 -b 0.0.0.0:8000 "app:app"
```

### With Nginx (recommended reverse proxy config)

```nginx
server {
    listen 80;
    server_name yourdomain.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }

    location /static {
        alias /path/to/autocare_express/static;
        expires 30d;
    }
}
```

### Deploy to Render / Railway

1. Push code to GitHub
2. Set environment variables in dashboard:
   - `SECRET_KEY`
   - `DEBUG=False`
   - `DATABASE_URL=sqlite:///database.db`
3. Set start command: `gunicorn -w 4 app:app`

### Deploy to VPS

```bash
# Install dependencies
sudo apt update && sudo apt install python3-pip python3-venv nginx -y

# Setup app
git clone <your-repo> /var/www/autocare
cd /var/www/autocare
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Run with systemd
sudo nano /etc/systemd/system/autocare.service
```

**systemd service file:**

```ini
[Unit]
Description=AutoCare Express
After=network.target

[Service]
User=www-data
WorkingDirectory=/var/www/autocare
Environment=FLASK_ENV=production
ExecStart=/var/www/autocare/venv/bin/gunicorn -w 4 -b 127.0.0.1:8000 app:app
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable autocare
sudo systemctl start autocare
```

---

## 📁 Project Structure

```
autocare_express/
├── app.py              # Main Flask application & all routes
├── models.py           # Database schema, initialization, seeding
├── utils.py            # Auth decorators, validation, chatbot, helpers
├── config.py           # Development / Production config classes
├── logger.py           # Rotating file logger setup
├── requirements.txt    # Python dependencies
├── .env                # Environment variables (never commit to git)
├── database.db         # SQLite database (auto-created on first run)
├── logs/               # Application & error logs
├── static/
│   ├── css/main.css    # All styles (mobile-first, responsive)
│   ├── js/main.js      # Shared JS utilities, auth, chatbot
│   └── uploads/        # Uploaded part images
├── templates/
│   ├── base.html       # Base layout: navbar, footer, chatbot
│   ├── index.html      # Homepage
│   ├── register.html   # User registration
│   ├── login.html      # Login
│   ├── otp.html        # OTP verification
│   ├── forgot.html     # Password reset
│   ├── booking.html    # Service booking
│   ├── tracking.html   # Booking tracker
│   ├── parts.html      # Parts marketplace
│   ├── cart.html       # Shopping cart
│   ├── payment.html    # Payment page
│   ├── orders.html     # Order history
│   ├── reviews.html    # Reviews & ratings
│   └── admin.html      # Admin dashboard
└── tests/
    └── test_app.py     # Unit tests (pytest)
```

---

## 🔐 Security Notes

- Passwords hashed with bcrypt (cost factor 12)
- SQL injection prevented via parameterized queries
- Role-based access (admin routes protected)
- Session-based auth with secure cookie settings
- File uploads restricted to image types only
- Input sanitization on all form fields

---

## 💰 Currency

All prices stored as numeric values and displayed as **₹ (Indian Rupees)** with proper Indian formatting (e.g., ₹1,500).

---

## 🤖 Default Chatbot Keywords

| Keyword   | Response |
|-----------|----------|
| book      | Booking instructions |
| track     | Tracking instructions |
| service   | Service list |
| price     | Pricing info |
| payment   | Payment methods |
| part      | Parts marketplace |
| hours     | Working hours |
| cancel    | Cancellation info |
| review    | Review submission |
| help      | All options |
