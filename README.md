# EduPath
An AI-Powered University Opportunity Discovery and Personalized Guidance Platform.

> **Status: work in progress.** See [docs/DEVELOPMENT_CHECKLIST.md](docs/DEVELOPMENT_CHECKLIST.md) for what is built and tested.

## Layout
- `backend/` – Flask API (`backend/app`), migrations, tests, `run.py`
- `ai_engine/` – independent, rule-based recommendation engine (no Flask/DB dependency); see its README
- `legacy/fastapi_prototype/` – archived, unmodified FastAPI prototype (not part of EduPath; see its README and [docs/INTEGRATION_AUDIT.md](docs/INTEGRATION_AUDIT.md))
- `streamlit_app/`, `frontend/`, `database/`, `docker/` – planned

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

## Tests
```powershell
pytest            # ai_engine + backend tests (in-memory SQLite, no MySQL needed)
```
