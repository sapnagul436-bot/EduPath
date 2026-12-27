# EduPath
An AI-Powered University Opportunity Discovery and Personalized Guidance Platform.

> **Status: working application, not yet production-verified (MySQL 8 and Docker builds have not been run).** See [docs/DEVELOPMENT_CHECKLIST.md](docs/DEVELOPMENT_CHECKLIST.md) for what is built and tested.

## Layout
- `backend/` – Flask API (`backend/app`), migrations, tests, `run.py`
- `ai_engine/` – independent, rule-based recommendation engine (no Flask/DB dependency); see its README
- `legacy/fastapi_prototype/` – archived, unmodified FastAPI prototype (not part of EduPath; see its README and [docs/INTEGRATION_AUDIT.md](docs/INTEGRATION_AUDIT.md))
- `backend/app/web`, `backend/app/templates`, `backend/app/static` – the web application (pages, vanilla JS, vendored Bootstrap/fonts)
- `docker/` – Dockerfile, compose, nginx (written, never built here); `docs/openapi.json` – generated API description
- `streamlit_app/`, `frontend/`, `database/` – empty placeholders (the Streamlit analytics app is not built)

## Quick start (Windows PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env        # then edit SECRET_KEY and MYSQL_* values
# Create the database in MySQL 8:  CREATE DATABASE edupath CHARACTER SET utf8mb4;
cd backend
flask --app run db upgrade
flask --app run seed-core
$env:EDUPATH_ADMIN_PASSWORD = "choose-a-strong-password"
flask --app run create-superadmin --email you@example.com
cd ..
python backend/run.py              # http://127.0.0.1:5000/api/v1/health
```

## Try it with demo data (SQLite, no MySQL needed)
```bash
export DATABASE_URL=sqlite:///edupath-demo.db SECRET_KEY=dev-only-not-secret
cd backend
flask --app run db upgrade && flask --app run seed-core && flask --app run seed-demo
flask --app run run            # http://127.0.0.1:5000
```
`seed-demo` is safe to repeat (it stops if UET Mardan already exists), never touches an existing database and refuses to run in production.
Every demo account uses the password `EduPath@Demo1`: `ayesha.khan@example.com` (student), `org.techbridge@example.com` (organization),
`reviewer.global@example.com`, `admin.uetm@example.com` (university admin), `superadmin@example.com`. The data is sample content (example.com links), not real offers.

## Deploy
See `docker/docker-compose.yml` (MySQL 8 + Gunicorn + scheduler + nginx) and `.env.example`. Set a real `SECRET_KEY`, database passwords and `TRUSTED_PROXY_HOPS=1` behind nginx; terminate TLS in front. Schedule `flask send-deadline-reminders` daily and `flask send-notification-emails` every few minutes (the compose `scheduler` service does this).
API description: `docs/openapi.json` or `GET /api/v1/openapi.json`.

## Tests
```powershell
pytest            # ai_engine + backend tests (in-memory SQLite, no MySQL needed)
```
