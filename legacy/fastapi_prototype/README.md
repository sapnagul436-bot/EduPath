# Legacy FastAPI prototype (archived)

**Status: archived, not part of EduPath. Do not import from the application, and do not add new features here.**

The official EduPath architecture is the Flask application in [`backend/app`](../../backend/app) with the recommendation
engine in [`ai_engine/`](../../ai_engine). This folder preserves, unmodified, the early prototype that was merged to
`main` before the architectures were unified, so no contributor's work is lost.

## Contents (byte-identical to `main` at commit `026c5d0`)

| File | What it was | Replaced by |
|---|---|---|
| `backend/app.py` | FastAPI app with `GET /api/health` (PR #2) | `create_app()` in `backend/app/__init__.py`; health at `/api/v1/health` (alias `/api/health` kept) |
| `backend/routes/profile.py` | In-memory `GET/PUT /api/profile/{id}` (PR #3) | `GET/PATCH /api/v1/students/me` (authenticated, database-backed) |
| `backend/models/student.py`, `backend/models/opportunity.py` | Pydantic models using free-text names | SQLAlchemy models in `backend/app/models/` and validators in `backend/app/schemas/` (IDs, not names) |
| `recommendation_engine.py` | Stdlib rule-based engine with a runnable demo | `ai_engine/` (configurable weights, eligibility kept separate from relevance, tests) |

## Attribution
- **Raheela** (GitHub `Raheela-786`, commits as `icreativez-raheela`): FastAPI app and health check (PR #2), profile API (PR #3).
- **sapnagul436-bot** (project owner): the recommendation engine prototype and the Pydantic model definitions.

Ideas from this prototype that were carried into the main code base: the `/api/health` path, the "needs review" concept
for missing information (now the *Possibly Eligible* / *Eligibility Unknown* statuses), and per-opportunity
*related interests* (now the `related_interests` field).

## Running it (optional, for reference only)
It needs FastAPI, which is intentionally not in any EduPath requirements file:
```powershell
cd legacy\fastapi_prototype
pip install fastapi uvicorn
uvicorn backend.app:app --reload     # http://127.0.0.1:8000/api/health
python recommendation_engine.py      # prints the demo recommendations
```
Known limitations of the prototype (why it was retired): no authentication (any caller can read or overwrite any
profile), profiles are lost on restart, matching by name rather than ID, a `date` deadline raises `TypeError`, and
ineligible results are discarded without explanation.
