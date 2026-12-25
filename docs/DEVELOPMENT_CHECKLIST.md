# EduPath development checklist

Status key: ✅ done and tested · 🟡 partly done · ⬜ not started. Only items with executed tests are marked ✅.

## Repository state found at start (commit `5150dd7`)

| Area | Found |
|---|---|
| Backend | `backend/models/student.py`, `backend/models/opportunity.py` — Pydantic validators only (no Flask, no DB) |
| Frontend / Database / AI / Streamlit | Nothing. `Backend`, `Database`, `Frontend`, `Ai recommendation` were 1-byte placeholder files |
| Config / deps / tests / docs | `.gitignore` (Python template) and a 2-line README only |

### Changes to existing files, and why
- `backend/models/student.py` and `backend/models/opportunity.py` (Pydantic validators) were first moved with `git mv` to `backend/app/schemas/legacy_*.py`. After `main` gained Raheela's FastAPI prototype that uses the same files, they were archived **verbatim** (with the rest of the prototype) under `legacy/fastapi_prototype/` and the unused `legacy_*` copies removed. See `docs/INTEGRATION_AUDIT.md`.
- Four 1-byte placeholder files removed: they would clash with the real folders on case-insensitive Windows, and `Ai recommendation` is not a valid Python package name.

## Phases

| # | Phase | Status | Notes |
|---|---|---|---|
| 1 | Architecture and project setup | ✅ | App factory, config, extensions, folder layout, `pytest.ini`, requirements, `.env.example` |
| 2 | Database schema and models | 🟡 | All 35 required tables + `password_reset_tokens`; initial Alembic migration applied on **SQLite only** — MySQL 8 run still to do |
| 3 | Authentication and authorization | ✅ | Register (student/org), login, logout, me, reset, change password, lockout, RBAC decorators, audit log |
| 4 | Academic structure | ✅ API | CRUD + soft delete + university scoping. Admin UI pending |
| 5 | Student profile | ✅ API | Profile, skills, interests, completion. UI pending |
| 6 | Opportunity management | ✅ API | Create/edit/delete, full review workflow with history + audit, org verification gate, search/filter/sort/paginate, DB-level publish guard. See "Phase 6 details" below. No UI yet |
| 7 | Main frontend | ⬜ | |
| 8 | AI recommendation engine | ✅ | `ai_engine/` — 135 tests |
| 9 | Recommendation API integration | ✅ API | `/api/v1/recommendations`: 6 strategies, per-opportunity explanation, feedback, logging, bulk-loaded pool, one application timezone. See "Phase 9 details". No UI yet |
| 10 | AI assistant | ⬜ | |
| 11 | Saved opportunities + application tracking | ✅ API | `/api/v1/saved`, `/api/v1/applications` (self-reported tracker with history). See "Phase 11 details" and `docs/API.md`. No UI yet |
| 12 | Notifications | 🟡 | Model with dedupe key, plus `services/notifications.notify()` used for organization approve/reject/publish and organization verification. List/unread/mark-read API, deadline and relevance alerts, email delivery not started |
| 13 | Admin dashboard / analytics | ⬜ | |
| 14 | Streamlit app | ⬜ | |
| 15 | Integration, seed data (5 unis, 20+ programmes, 15+ students, 30+ opportunities) | ⬜ | `flask seed-core` seeds roles, permissions, 20 categories |
| 16 | Security and E2E tests | 🟡 | Auth/RBAC/scoping covered; CSRF is on in production config but disabled in tests |
| 17 | Docs, Docker, OpenAPI | ⬜ | |

## Phase 6 details — opportunity management (verified by tests)

Test status at the end of Phase 6: **277 passed** (155 from earlier phases + 122 new). Total after integration: 328; after Phase 9: 375; after Phase 11: **507**.
New tests: `test_opportunities_workflow.py` (50), `test_opportunities_search.py` (53), `test_opportunity_service.py` (13), `test_organizations.py` (5), `test_migrations.py` (1, real Alembic upgrade/downgrade/upgrade on SQLite).

### Workflow (`services/opportunities.py`, table `TRANSITIONS`)
```
draft ─submit→ pending_review ─start_review→ under_review ─verify→ verified ─approve→ approved ─publish→ published ─archive→ archived
  ↑ withdraw ───┘                    └────────── reject (needs a note; any review stage) ──────────→ rejected ─submit→ …
published ─deadline passes + `flask expire-opportunities`→ expired ─archive→ archived
```
| Action | Permission | Notes |
|---|---|---|
| submit / withdraw | `opportunity.create` + owner or in-scope staff | submit needs description ≥ 20 chars, no past deadline; **organizations must be verified** |
| start_review, verify | `opportunity.review` + in scope | verify needs an official `source_url`; optional separate-verifier rule |
| approve | `opportunity.approve` + in scope | |
| reject | review or approve + in scope | note ≥ 3 chars; history kept; owner may edit and resubmit |
| publish, archive | `opportunity.publish` + in scope | publish requires `approved` **and** verified, source URL, deadline not passed |

Editing: owners (organizations) may edit `draft`, `pending_review`, `rejected`. Staff in scope may edit any non-archived/expired state. A *material* edit (anything except summary, keywords, subcategory) to a verified/approved/published opportunity sends it back to `pending_review`, clears verification, and unpublishes it. No-op patches change nothing and write no history.

### Scoping rules (chosen by me — please confirm)
- Super admin: everything. University admin / reviewer with a university: opportunities they own (`owner_university_id`) **plus** organization submissions restricted *only* to their university. Reviewer without a university ("global"): the un-owned queue (all organization submissions). Organization: its own.
- Consequence: an organization opportunity open to all universities can be published only by a super administrator (global reviewers lack `opportunity.publish`).
- A university-scoped staff member may restrict eligibility only to their own university (or leave it open to all) and may reference only their own university's departments/programmes.
- Drafts/in-review items are invisible (404, not 403) outside scope. Published items are public, including to students of other universities — eligibility is reported, not hidden.

### Endpoints (all under `/api/v1`)
`GET /opportunity-categories` · `GET /opportunities` (public search) · `GET /opportunities/manage` (role-scoped) · `GET/PATCH/DELETE /opportunities/<id>` · `GET /opportunities/<id>/related` · `GET /opportunities/<id>/history` · `POST /opportunities` · `POST /opportunities/<id>/{submit,withdraw,start_review,verify,approve,reject,publish,archive}` · `GET /organizations/me` · `POST /organizations/me/verification` · `GET /organizations` · `POST /organizations/<id>/{verify,reject}` (super admin only).
Search filters: `q` (title, provider, summary, description, keywords), `provider`, `category` (slug), `university_id`, `department_id`, `programme_id`, `degree_level`, `semester`, `cgpa`, `open_to_all`, `location`, `location_type`, `deadline_from/to`, `skills` (any), `sort=latest|deadline|relevance`, `page`, `per_page` (≤100); manage adds `status`, `verification_status`, `mine`. Responses use the `{success, data, meta}` / `{success:false, error:{code,message,details}}` envelope. Unknown query params are ignored; unknown JSON body fields are rejected (blocks mass assignment of `status`, `verification_status`, etc.).

### Schema change
Migration `b7c1d2e3f4a5`: CHECK `publication_status <> 'published' OR verification_status = 'verified'` on `opportunities`, so even a code bug or manual SQL cannot store a published-but-unverified row (tested).

### Changes to earlier code (all tests from earlier phases still pass)
- `User.set_password` reads `PASSWORD_HASH_METHOD` from config (production default unchanged: PBKDF2-SHA256, 600k iterations; test config uses 1000 for speed).
- `profiles.get_or_create_named` public alias added (reused for opportunity skills).
- Test-only: `conftest` clears Flask-Login's cached user after each request (the fixture's long-lived app context otherwise leaks the first logged-in user between test clients).

### Known limitations / not done in Phase 6
- **MySQL 8 untested.** Migrations and tests run on SQLite only (no MySQL server or Docker daemon in this environment). The CHECK constraint needs MySQL ≥ 8.0.16 to be enforced.
- **Expiry needs a scheduler.** `flask expire-opportunities` must be run daily (cron / Task Scheduler). Until then, expired items are already hidden from public search by deadline, but their `status` stays `published`.
- `sort=relevance` scores at most the 500 newest matching opportunities (`meta.relevance_truncated` is set when more exist) and needs a signed-in student; otherwise it falls back to `latest` with `meta.relevance_applied=false`. Relevance and "related" use text/skill similarity from the rule-based engine, not a trained model.
- List endpoints do one extra small query per item for required/preferred skills (N+1); fine at `per_page ≤ 100`, not optimised.
- Search uses `LIKE` (no full-text index); fine for thousands of rows, not for millions.
- No notification for staff when something enters their review queue, no email delivery, no UI, no OpenAPI document yet (Phase 17).
- Category management endpoints (create/disable) and organization profile editing are not built; categories are seeded by `flask seed-core`.
- A rejected opportunity's verification is marked `rejected`; reviewers cannot "un-reject" without the owner resubmitting.

## Phase 9 details — recommendation API (verified by tests)

Student-only (`student` role; super administrators are deliberately **not** waved through: they have no profile and their feedback would pollute analytics). Ownership is implicit, so no student id appears in any URL.

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/recommendations` | `mode` = `personalized` (default), `department`, `cross_disciplinary`, `saved`, `latest`, `deadline`; `limit` 1–50, `include_ineligible`, `min_score`, `category` (slug), `language` (`en`/`ur`), `within_days` (deadline mode). Unknown parameters are rejected (422) |
| `GET /api/v1/recommendations/<id>` | Engine assessment of one *public* opportunity for me: status, reasons, missing info, matching skills/interests, explanation (404 for anything not public) |
| `POST /api/v1/recommendations/<id>/feedback` | `{useful: bool, comment?}`; one row per student and opportunity, a second submission replaces it; audited |
| `GET /api/v1/recommendations/feedback` | My own feedback only |

- Response items carry the engine fields (`relevance_score`, `eligibility_status`, `eligibility_reasons`, `missing_info`, `matching_*`, `score_breakdown`, `explanation`) plus an `opportunity` summary. `latest` and `deadline` are **not personalised**, and items say so (`personalised: false`, no eligibility fields), so the UI cannot present them as "eligible for you".
- `meta` reports `candidates`, `returned`, `excluded`, `excluded_reasons` (excluded items are accounted for, not silently lost), `pool_truncated`, `processing_ms`.
- Every call writes a `recommendation_logs` row (mode, counts, timing, result ids/scores only; no profile text). Engine failures are logged with the exception *type* only and returned as a generic 503.
- Rate limit: `RATELIMIT_RECOMMEND` (default `60 per minute`), applied **per endpoint** (each route has its own budget). Verified by tests that enable the limiter (it is off in the testing config). Note: before this, no endpoint in the project (including login/registration/password reset) had a test proving its limit fires; only the Phase 9 limit is covered so far.
- Candidate pool: published, verified, not deleted, not past deadline, newest first, capped at 500. Loaded with a constant number of queries (tested: 5 vs 45 opportunities issue the same number of statements). This removes the per-item query cost listed as a Phase 6 limitation **for the recommendation endpoints**; opportunity search with `sort=relevance` is unchanged.

### Bug found and fixed while building it: two different "today"s
The application used the UTC date, the engine used the server's local date. For several hours a day an opportunity could pass the database filter and be judged expired by the engine (or the reverse), and `days_left` was off by one. Now there is a single `services.opportunities.today()` in `APP_TIMEZONE` and every engine instance is built through `make_engine()` with that date. Regression tests: `test_timezone.py` (mutation-checked).

**Decision for you:** `APP_TIMEZONE` defaults to `Asia/Karachi` because the first university is UET Mardan. Deadlines are interpreted as calendar dates in that zone. Change the environment variable for a deployment elsewhere. `tzdata` was added to the requirements (Windows has no system timezone database).

### Not done / limitations
- No notifications from recommendations yet (new relevant opportunity, deadline reminder): Phase 12.
- `saved` mode works from `saved_opportunities`, but there is no API to save an opportunity yet (Phase 11), so it is only exercised by tests that insert rows directly.
- Feedback is stored but not yet fed back into ranking. It is available for the evaluation metrics and analytics (Phase 13).
- Only the first 500 newest candidates are scored.

## Phase 11 details — saved opportunities and application tracker (verified by tests)

Full endpoint reference: `docs/API.md`.

**Internal tracking vs external submission.** EduPath has no integration with any organization, so it cannot submit an application or know whether one arrived. The tracker is the student's own record: statuses are labelled "(self-reported)", every response includes `tracking.submitted_through_edupath = false` and `verified_by_organization = false`, opportunity cards carry the organization's real `application_url`, and there is no "submit" endpoint (a test scans the route table). If a real submission integration is ever built it must be a separate, clearly named feature.

- Saved: idempotent save, unsave, list with category / title / availability filters, two sort orders, pagination. Availability (`open` / `closed` / `unavailable`) is computed; withdrawn opportunities shrink to `{id, title, availability}`.
- Tracker: create (duplicate → 409), status changes with a history row each (optional note), notes, personal deadline, applied date rules, list with per-status counts, delete. Cannot skip "applied"; can step backwards to correct mistakes.
- Security: student-only (shared `students_only_guard`; super admins are refused), every query filtered by owner, other students' ids behave exactly like missing ids (404), unknown fields rejected (no mass assignment of `user_id`/`opportunity_id`), audit trail without note text, rate-limited writes (`RATELIMIT_TRACKING`).
- Database: migration `d9e3f5a7b1c2` adds `application_status_history.note` and CHECK constraints `ck_tracker_status`, `ck_apphist_to_status`, `ck_apphist_from_status`. Existing unique constraints (`uq_saved_user_opp`, `uq_tracker_user_opp`) and cascades are exercised by tests. The migration test now inserts tracker rows, walks down through every revision and back up, and checks that the rows survive.
- Phase 9 follow-on: `GET /recommendations?mode=saved` now works end to end from the real save endpoint.
- Tests: `test_saved_and_applications.py` (132) covering auth per role and endpoint, validation, idempotency, constraints, transitions, ownership/IDOR, availability, audit, rate limiting and constant query counts (3 vs 33 items). Mutation-checked: removing the owner filter, the skip-applied rule, the student-only guard, or flipping the disclaimer each fail tests.

### Not done / limitations
- No UI yet (Phase 7). `GET /opportunities/{id}` does not yet include `is_saved` / `application` for the signed-in student; the saved list and recommendations do.
- No reminders for `personal_deadline` or saved-opportunity deadlines (Phase 12 notifications).
- Status changes are free-form by the student; they are never cross-checked against anything the organization says, by design.
- The `applied_on` date is allowed to be any past date, including before the opportunity existed.
- MySQL 8 is still unverified, including the new CHECK constraints (MySQL 8.0.16+ enforces them; older versions parse and ignore them).

## Integration of `main` (branch `integration/main-into-foundation`)

Status: ✅ merged and tested on the integration branch. **Not merged into `main`** (needs owner approval).

- [x] Audited PR #2 / #3 and all files changed on `main`
- [x] Flask app confirmed as the single official architecture; FastAPI prototype archived verbatim in `legacy/fastapi_prototype/` with attribution to Raheela (hash-pinned by tests)
- [x] No duplicate entry points, engines or `backend/app.py` collision (guarded by `test_repo_layout.py`)
- [x] `/api/health` alias added
- [x] `related_interests` added (migration `c8d2e4f6a7b9`, additive, reversible; validated, searchable, feeds the engine, non-material)
- [x] Engine parity with the prototype's own scenarios (`test_prototype_parity.py`)
- [ ] MySQL 8 run of both migrations (no server available here)
- [ ] Tell Raheela about the `/api/profile/{id}` → `/api/v1/students/me` change before merging to `main`

Test status: **328 passed** (277 original, of which one migration test was strengthened, + 51 new), deprecation warnings as errors. Full detail: `docs/INTEGRATION_AUDIT.md`.

## Next up
Phase 12 (notifications API, deadline and status reminders), then seed data (Phase 15) so the frontend has something to show.
