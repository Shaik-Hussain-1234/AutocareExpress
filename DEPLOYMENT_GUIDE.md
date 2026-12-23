# AutoCare Express – Cloud Deployment Guide

## Production Requirements
- WSGI Server: `gunicorn` (configured in `Dockerfile` and `Procfile`)
- Database: PostgreSQL (`DATABASE_URL` environment variable)
- Secret Management: `.env` (never commit `.env` to Git)
- HTTPS: Required in production for browser Geolocation API and `SESSION_COOKIE_SECURE=true`

## Environment Variables (`.env.example`)
- `FLASK_ENV=production`
- `SECRET_KEY=<strong-random-key>`
- `DATABASE_URL=postgresql+psycopg://user:pass@host:5432/autocare`
- `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`
- `SHIPROCKET_EMAIL`, `SHIPROCKET_PASSWORD`
- `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD`
- `GEMINI_API_KEY` or `OLLAMA_BASE_URL`

## Docker Deployment
```bash
docker build -t autocare-express .
docker run -d -p 5000:5000 --env-file .env --name autocare autocare-express
```

## Health Check Endpoint
`GET /health` returns HTTP `200` with `{"status": "healthy", "database": "connected"}`.
