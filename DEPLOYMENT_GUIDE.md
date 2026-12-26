# Deploy your existing AutoCare Express project on GitHub + Render

## First: local verification
- Stop the old Flask server in its command window (Ctrl+C). Back up the previous folder, SQLite database and private uploads. Do not overwrite your only copy.
- Extract the new ZIP into `Downloads\AutoCareExpress_Fixed`. Check that app.py, requirements-deploy.txt, render.yaml, templates, static and START_AUTOCARE.bat are all visible at the same level.
- Run START_AUTOCARE.bat from the extracted folder. The local URL is http://127.0.0.1:5001/. If preserving an existing local installation, restore a backup copy of autocare.db and private_storage into the extracted folder before first startup; keep the original safe. Schema startup adds required missing tables/columns, not a full migration history.
- Demo credentials are in README.md; the launcher explicitly enables local demo mode. Try a new customer, mechanic dashboard workflow, loyalty reward and checkout. Local launcher now uses port 5001; verify /health returns build autocare-20261226-r3. Render continues to use its assigned PORT.

## 1. Upload the code to the repository
Use your existing repository: https://github.com/Shaik-Hussain-1234/AutocareExpress.
Open it in GitHub, choose Add file > Upload files (or use Git locally), and upload the **contents** of the extracted folder, not the ZIP or an enclosing folder. Keep hidden files .github, .gitignore, .python-version and .env.example. Backup the old Git revision before replacing code. Delete obsolete files only after reviewing the diff. Do not force push. GitHub may not accept hidden folders through drag/drop depending on browser; Git on Windows is better for full-history updates. Do not send .env, local databases, uploads, venv, private photos, logs or credentials.
Confirm app.py and render.yaml are at the repository root.

## 2. Render hosting (recommended: Blueprint)
1. Log in at https://dashboard.render.com/ and connect GitHub.
2. Select New > Blueprint; choose AutocareExpress and the branch containing this updated code. Render reads render.yaml and creates the Python service and database. Choose actual available plan(s). Enter Google Maps key if requested (or leave blank and configure after deployment if permitted). The provided blueprint is a free-plan starting point; **free PostgreSQL databases expire after 30 days**, so for reliable lasting storage choose a paid database or a durable externally hosted PostgreSQL database. Do not keep important data in an expiring service.
3. Production settings in the blueprint: Flask production, generated SECRET_KEY, HTTPS secure cookies, online payments only, test mode, database connection string from the PostgreSQL service. For existing Render deployments remove outdated PYTHON_VERSION environment overrides so the repository's .python-version (3.12) applies. Do not regenerate SECRET_KEY every deployment. Keep credentials in Render Environment.
4. Check Events and Logs. Wait for the health check to pass. Open the unique HTTPS service URL displayed by Render. Then open its /health endpoint, which should show healthy and database connected.

## 3. Manual alternative: New Web Service
If not using Blueprint, connect the same repo and branch. Set:
- Runtime: Python
- Root Directory: EMPTY when app.py is at repository root; if nested set exact folder containing app.py.
- Build Command: `python -m pip install -r requirements-deploy.txt && python -m pip check && python -m compileall -q app.py routes services`
- Start Command: `gunicorn app:app --no-control-socket --bind 0.0.0.0:$PORT --workers 1 --timeout 120`
- Health Check Path: `/health`
- Flask environment: `FLASK_ENV=production`
- `SECRET_KEY`: generate a strong stable random key (e.g. run `python -c "import secrets; print(secrets.token_hex(32))"` locally).
- `DATABASE_URL`: Render PostgreSQL internal connection URI or another supported durable PostgreSQL URI, never a SQLite file on an ephemeral server. The app adapts postgres:// and postgresql:// URLs to psycopg.
- `SESSION_COOKIE_SECURE=true`, `LOCAL_DEMO_MODE=false`, `PAYMENT_MODE=test`, `PAYMENT_GATEWAY=auto`, `ALLOW_OFFLINE_PAYMENTS=false`.
- `PUBLIC_BASE_URL`: service's actual HTTPS URL (Render's RENDER_EXTERNAL_URL is used if not explicitly set).
- Optional provider secrets as described below.

## 4. Enable actual provider features
- Google Cloud Console: enable Places API (New) and Geocoding API v4 as needed, configure billing/quota, restrict key to required server APIs, add GOOGLE_MAPS_API_KEY in Render Environment. Search Ghatkesar, Karimnagar, Siddipet, NH 44 near Karimnagar with an appropriate radius. Results depend on actual geocode and provider coverage. Test GPS with HTTPS and browser permission. No keys exposes OpenStreetMap fallback, not fabricated businesses.
- Cashfree: PAYMENT_SETUP.md includes sandbox credentials and webhook steps. Razorpay remains optional. Never make live charges until verification and settlement setup pass.
- In-app notifications work without SMS. For real SMS, set private TWILIO variables and enable SMS; opt in, limit test numbers, and satisfy provider/carrier requirements. Use Brevo for optional email. Register your own production accounts; demo accounts are intentionally not seeded.
- Persist private files and user uploads on durable object storage or configured persistent volume. Render free services use ephemeral disk; uploaded files will not reliably survive deploys. Before a real launch, configure durable rate limiting, backups, monitoring, background reminder cron and upload storage. Verify PostgreSQL schema against a backup and practice a restore.

## 5. Fixing deployment errors
| Symptom | Verify |
| --- | --- |
| app.py not found / ModuleNotFoundError | Correct repo, branch, root directory, dependency install logs |
| Dependency wheel or Python version error | .python-version 3.12, no old PYTHON_VERSION override, exact build command |
| No open port detected | Gunicorn start command with 0.0.0.0:$PORT, not python app.py on localhost |
| Startup SECRET_KEY or DATABASE_URL error | Set required environment variables and database access |
| Database initialization failed | Database active, connection URL correct, permissions and schema; read server Logs |
| Health check 503 | Database and required tables must be accessible; inspect Logs |
| Maps empty / payment not configured | Valid API keys, correct API activation, test/live credentials, billing/domain settings |
| Old project opens | Confirm Render branch and selected commit; deploy latest commit, then hard refresh |

Official references: https://render.com/docs/deploy-flask ; https://render.com/docs/python-version ; https://render.com/docs/free ; https://render.com/docs/blueprint-spec.
Do not treat a passing local smoke test as proof of a production deployment. The real hosted URL is created in your Render account; this archive has not been publicly deployed. No guarantee that a different provider, account, database or network will have no errors.
