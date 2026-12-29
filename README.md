# EduPath
An AI-Powered University Opportunity Discovery and Personalized Guidance Platform.

> **Status: working application.** Tested on SQLite and on real MySQL 8, and built and smoke-tested in Docker by GitHub Actions. Not verified: live SMTP, a live LLM, TLS/production hosting, browsers other than Chromium. See [docs/AUDIT.md](docs/AUDIT.md) and [docs/DEVELOPMENT_CHECKLIST.md](docs/DEVELOPMENT_CHECKLIST.md).

## Layout
- `backend/` – Flask API (`backend/app`), migrations, tests, `run.py`
- `ai_engine/` – independent, rule-based recommendation engine (no Flask/DB dependency); see its README
- `legacy/fastapi_prototype/` – archived, unmodified FastAPI prototype (not part of EduPath; see its README and [docs/INTEGRATION_AUDIT.md](docs/INTEGRATION_AUDIT.md))
- `backend/app/web`, `backend/app/templates`, `backend/app/static` – the web application (pages, vanilla JS, vendored Bootstrap/fonts)
- `docker/` – Dockerfile, compose (MySQL 8, Redis, web, scheduler, nginx), nginx; `.github/workflows/ci.yml` – tests, MySQL 8 job, Docker build + smoke test
- `streamlit_app/` – staff-only analytics app that reads the REST API (see its README)
- `docs/` – API.md, openapi.json, AUDIT.md (gap analysis, bugs, security audit), DEPLOYMENT.md, DEVELOPMENT_CHECKLIST.md, evidence/ (screenshots)
- `frontend/`, `database/` – empty placeholders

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
`docker compose --env-file .env -f docker/docker-compose.yml up -d --build` (MySQL 8 + Redis + Gunicorn + scheduler + nginx). Full guide with configuration, migrations, backups and troubleshooting: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). API description: `docs/openapi.json` or `GET /api/v1/openapi.json`.

## Streamlit analytics
`pip install -r streamlit_app/requirements.txt && EDUPATH_API_URL=http://localhost:5000 streamlit run streamlit_app/app.py` (staff accounts; role-scoped by the API).

## Tests
```bash
pip install -r requirements.txt -r streamlit_app/requirements.txt
pytest -o addopts="" -W error::DeprecationWarning          # ai_engine + backend, in-memory SQLite (6 concurrency tests and 1 Redis test skip)
# the same suite on a real server (create edupath_test, edupath_test_gw0, edupath_test_gw1 first; unique per xdist worker):
pip install pytest-xdist
TEST_DATABASE_URL='mysql+pymysql://user:pw@127.0.0.1:3306/edupath_test?charset=utf8mb4' TEST_REDIS_URL=redis://127.0.0.1:6379/0 \
  pytest -n 2 -o addopts="" -W error::DeprecationWarning
```
Browser scripts (Playwright, run against the demo database): [tests/e2e/README.md](tests/e2e/README.md).
