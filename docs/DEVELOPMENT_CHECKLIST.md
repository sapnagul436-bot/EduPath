# EduPath development checklist

Status key: ✅ done and tested · 🟡 partly done · ⬜ not started. Only items with executed tests are marked ✅.

## Repository state found at start (commit `5150dd7`)

| Area | Found |
|---|---|
| Backend | `backend/models/student.py`, `backend/models/opportunity.py` — Pydantic validators only (no Flask, no DB) |
| Frontend / Database / AI / Streamlit | Nothing. `Backend`, `Database`, `Frontend`, `Ai recommendation` were 1-byte placeholder files |
| Config / deps / tests / docs | `.gitignore` (Python template) and a 2-line README only |

### Changes to existing files, and why
- `backend/models/student.py` → `backend/app/schemas/legacy_student_profile.py` and `backend/models/opportunity.py` → `backend/app/schemas/legacy_opportunity.py` (`git mv`, content unchanged). They are Pydantic validators, so they belong under `schemas/`, not `models/` (which now holds SQLAlchemy models). They use single department/degree strings, semester and CGPA as required fields; the new schema is relational and those fields are optional. They are kept for reference and are not imported.
- Four 1-byte placeholder files removed: they would clash with the real folders on case-insensitive Windows, and `Ai recommendation` is not a valid Python package name.

## Phases

| # | Phase | Status | Notes |
|---|---|---|---|
| 1 | Architecture and project setup | ✅ | App factory, config, extensions, folder layout, `pytest.ini`, requirements, `.env.example` |
| 2 | Database schema and models | 🟡 | All 35 required tables + `password_reset_tokens`; initial Alembic migration applied on **SQLite only** — MySQL 8 run still to do |
| 3 | Authentication and authorization | ✅ | Register (student/org), login, logout, me, reset, change password, lockout, RBAC decorators, audit log |
| 4 | Academic structure | ✅ API | CRUD + soft delete + university scoping. Admin UI pending |
| 5 | Student profile | ✅ API | Profile, skills, interests, completion. UI pending |
| 6 | Opportunity management | ⬜ | Models exist; lifecycle API, search/filter, review workflow not written |
| 7 | Main frontend | ⬜ | |
| 8 | AI recommendation engine | ✅ | `ai_engine/` — 135 tests |
| 9 | Recommendation API integration | ⬜ | Model→engine adapters (`to_engine_input`) exist and are contract-tested |
| 10 | AI assistant | ⬜ | |
| 11 | Application tracking | ⬜ | Models only |
| 12 | Notifications | ⬜ | Model with dedupe key only |
| 13 | Admin dashboard / analytics | ⬜ | |
| 14 | Streamlit app | ⬜ | |
| 15 | Integration, seed data (5 unis, 20+ programmes, 15+ students, 30+ opportunities) | ⬜ | `flask seed-core` seeds roles, permissions, 20 categories |
| 16 | Security and E2E tests | 🟡 | Auth/RBAC/scoping covered; CSRF is on in production config but disabled in tests |
| 17 | Docs, Docker, OpenAPI | ⬜ | |

## Next up
Phase 6: opportunity service and API (create/edit, status transitions with review history, "no publish unless verified" rule, search/filter/pagination), then phase 9 (recommendation endpoints).
