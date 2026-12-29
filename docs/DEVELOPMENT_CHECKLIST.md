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
| 7 | Main frontend | ✅ | Server-rendered shells + vanilla JS on `/api/v1`, Bootstrap 5 vendored (no CDN), English/Urdu with RTL. 16 pages for 5 roles. See "Web frontend" below |
| 8 | AI recommendation engine | ✅ | `ai_engine/` — 135 tests |
| 9 | Recommendation API integration | ✅ API | `/api/v1/recommendations`: 6 strategies, per-opportunity explanation, feedback, logging, bulk-loaded pool, one application timezone. See "Phase 9 details". No UI yet |
| 10 | AI assistant | ✅ API | `/api/v1/assistant`: grounded, bilingual chat with stored history; rule-based by default, optional LLM behind a grounding guard. See "Phase 10 details". Real LLM provider untested |
| 11 | Saved opportunities + application tracking | ✅ API | `/api/v1/saved`, `/api/v1/applications` (self-reported tracker with history). See "Phase 11 details" and `docs/API.md`. No UI yet |
| 12 | Notifications | ✅ API | `/api/v1/notifications` (centre, unread count, read one/all, history, preferences), workflow + tracker notifications, deadline reminders (`flask send-deadline-reminders`), opt-in e-mail dispatch, English/Urdu. See "Phase 12 details" and `docs/API.md`. No UI yet; e-mail untested against a real SMTP server |
| 13 | Admin dashboard / analytics | ✅ | `/api/v1/analytics/overview` (role-scoped) + dashboards for organization, reviewer, university admin, super admin. Exports/reports not built |
| 14 | Streamlit app | ⬜ | |
| 15 | Integration, seed data (5 unis, 20+ programmes, 15+ students, 30+ opportunities) | ✅ | `flask seed-demo`: 5 universities, 27 departments, 34 programmes, 16 students, 57 opportunities in every workflow state, all 20 categories. Safe to re-run; refuses production |
| 16 | Security and E2E tests | ✅ | Auth/RBAC/scoping/CSRF covered by pytest; 87-check real-browser security/responsive run and a full browser workflow run (see below). CSRF is off only in the test config |
| 17 | Docs, Docker, OpenAPI | 🟡 | `docs/openapi.json` generated from the routes and drift-tested; Docker/compose/nginx written but **never built or run** (no Docker daemon here) |

## Phase 6 details — opportunity management (verified by tests)

Test status at the end of Phase 6: **277 passed** (155 from earlier phases + 122 new). Total after integration: 328; after Phase 9: 375; after Phase 11: 507; after Phase 12: **637**.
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
- ~~No reminders for `personal_deadline` or saved-opportunity deadlines~~ — done in Phase 12.
- Status changes are free-form by the student; they are never cross-checked against anything the organization says, by design.
- The `applied_on` date is allowed to be any past date, including before the opportunity existed.
- MySQL 8 is still unverified, including the new CHECK constraints (MySQL 8.0.16+ enforces them; older versions parse and ignore them).

## Phase 12 details — notifications (verified by tests)

Endpoint reference: `docs/API.md`. Branch `feature/phase12-notifications`.

**Design**
- A notification stores a `message_key` + `params`; the text is rendered in the **reader's** language (English/Urdu) when it is read, so switching language re-renders history. `title`/`body` keep the English text and serve legacy rows. A test checks that every catalogue entry exists in both languages with the same placeholders.
- **No duplicates:** unique `(user_id, dedupe_key)`. `notify()` pre-checks, then inserts inside a SAVEPOINT and absorbs `IntegrityError`, so losing a race never poisons the caller's transaction. Reminder keys are built from the opportunity/tracker and the *window* (`deadline:{opp}:{7|3|1}`), never from the run time, so a re-run on any day cannot repeat them.
- **Preferences** gate *creation*: a disabled category creates no row. Four category switches (`application_updates`, `deadline_reminders`, `saved_opportunity_updates`, `review_updates`), `reminder_days` (1–5 unique days, 1–30, default 7,3,1) and `email_notifications`. Changes are audited.
- **Transactions:** workflow and tracker notifications are created in the same transaction as the change that causes them (a test forces a failure and checks that both roll back). Callers commit; the reminder job's caller commits and an `AuditLog` row `notification.reminders_run` records each run.
- **Reminder job** (`flask send-deadline-reminders [--date YYYY-MM-DD]`): idempotent, with catch-up (a missed day still produces the smallest window not yet passed). "Today" is the date in `APP_TIMEZONE`; the deadline day itself still counts (0 days left); the day after sends nothing. Reminders are sent for saved opportunities, tracked-but-not-applied opportunities, the student's own `personal_deadline`, and closing-soon opportunities the student is **Eligible** for with relevance ≥ `REMINDER_MIN_RELEVANCE` (60). Nothing is sent for archived, expired, draft, unverified, unpublished or soft-deleted opportunities, to inactive users, or once the student has recorded `applied` or later.
- **Workflow notifications:** staff creators hear about verify / approve / reject / publish done by someone else; organization owners hear approve / reject / publish (not "verified", an existing test pins this); organization verification/rejection reaches the owner; students who saved an opportunity are told when a published one is withdrawn. Nobody is told about their own action.
- **E-mail** (`flask send-notification-emails`): only for users who opted in, only while `MAIL_ENABLED` is on, in the user's language. Each row is claimed with a conditional `UPDATE emailed_at`, so two workers cannot send the same mail; a failed send releases the claim and is retried; rows older than 3 days are never mailed; legacy rows were marked as already emailed by the migration.
- **Honesty:** wording never says an application was submitted or received. Tracker notices say "you recorded ... (self-reported)"; a test scans every catalogue string in both languages for submission claims.
- **Security:** any authenticated role has its own centre, strictly own rows (another user's id is a 404 and is never modified; super admins cannot read other people's), unknown fields rejected, write endpoints share `RATELIMIT_TRACKING`.
- **Migration** `e1f4a6b8c2d3` (additive, reversible): new `notifications` columns + index `ix_notif_user_created`, new `notification_preferences` table. The migration test walks down through every revision and back up with notification rows present.
- **Performance:** the list endpoint uses the same number of queries for 3 or 40 notifications; the reminder job loads candidates in bulk and costs a constant ~6 statements per created notification. (A review of this phase found it reloaded the user and role permissions for every notification; fixed and pinned by a test.)
- **Tests:** `test_notifications_api.py` and `test_notification_jobs.py` (130). Mutation-checked: removing the owner filter, exact-day windows (no catch-up), run-time-dependent dedupe keys, "applied" not suppressing, submission-claiming wording, a job ignoring `APP_TIMEZONE`, and removing the publication/verification gates each fail tests. (Removing only the verification gate is an equivalent mutant: the database CHECK `ck_opp_published_requires_verified` already makes published-but-unverified rows impossible.)

### Not done / limitations
- No UI yet (Phase 7). The bell/badge needs the frontend.
- **Scheduling is external.** There is no in-process scheduler. Run `flask send-deadline-reminders` once a day (after midnight in `APP_TIMEZONE`) and `flask send-notification-emails` every few minutes, e.g. cron: `5 0 * * * cd /app && flask send-deadline-reminders` and `*/5 * * * * cd /app && flask send-notification-emails`. Both are safe to run repeatedly or concurrently.
- E-mail has only been tested with a fake sender, never a real SMTP server.
- No "new relevant opportunity" alerts, only closing-soon alerts.
- Withdrawing a published opportunity by editing a material field (which reverts it to pending review) does not notify students who saved it; archiving does.
- The first reminder run for a new student scores their candidates with the engine (fine at current scale; revisit with thousands of students).
- Organization owners are not told about "verified" (by design, pinned by an existing test).
- MySQL 8 is still unverified, including this migration. I rendered it to MySQL SQL offline (`flask db upgrade d9e3f5a7b1c2:e1f4a6b8c2d3 --sql`) and read it, which checks syntax only.

## Phase 10 details — guidance assistant (verified by tests)

Reference: `docs/API.md`. Uses the existing `ai_conversations` / `ai_messages` tables (migration `f2a5b7c9d1e4` adds `ai_messages.sources`).
- **Grounding:** every fact comes from EduPath's database: public (published + verified) opportunities, the student's profile and the recommendation engine (`recommendations.generate` / `explain`). Intents (English and Urdu keywords): search, deadlines, eligibility, how to apply, tracker, profile, help. Asking about a draft, unverified or archived opportunity by its exact title reveals nothing (tested).
- **No LLM needed:** with `LLM_PROVIDER` empty the deterministic answer is returned; no external calls. With `LLM_PROVIDER=anthropic` plus `LLM_API_KEY`/`LLM_MODEL` the model gets only the retrieved facts in the system prompt (opportunity text is marked as data), and its answer is discarded in favour of the rule-based one if the call fails, the answer is empty/over-long, or it contains a link that was not in the facts. The model is never called when nothing was retrieved.
- **Honesty:** answers never say an application was submitted; "how to apply" gives the organization's own link and says the tracker is only the student's record.
- **Bilingual:** Urdu script in the question, or `language=ur`, or the user's preferred language selects Urdu answers and Urdu engine explanations.
- **Security:** students only (403 for other roles including super admin), conversations private (other users get 404), message ≤ 1000 chars, ≤ 200 messages per conversation, unknown fields rejected, `RATELIMIT_ASSISTANT` (20/min) on chat and delete, audit has ids/intent but never message text.
- Tests: `test_assistant_api.py` (34). Mutation-checked: allowing non-public titles and disabling the link guard each fail a test.
- **Limitations:** intent detection is keyword-based (an unusual phrasing falls back to a recommendations search); the Anthropic client has never been run against the live API (tests use a fake provider); one grounded reply per message, no streaming; answers do not use earlier turns for retrieval (history is only passed to the model).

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

## Web frontend, seed data, OpenAPI and deployment (branch `feature/web-app-and-seed-data`)

**Test status: 722 passed** (671 + 51 new: seed 11, analytics 9, web 23, OpenAPI 5, proxy 3), deprecation warnings as errors, SQLite only. Browser scripts are in `tests/e2e/`.

**Run it locally**
```
cd backend
flask --app run db upgrade && flask --app run seed-core && flask --app run seed-demo
flask --app run run            # http://127.0.0.1:5000   (or: python backend/run.py)
```
Demo accounts (all use the password `EduPath@Demo1`, which is public: never load demo data into a real deployment):
`ayesha.khan@example.com` (student), `org.techbridge@example.com` (organization), `reviewer.global@example.com` and `reviewer.uetm@example.com` (reviewers),
`admin.uetm@example.com` (university admin, also `admin.uop|nust|lums|aku@example.com`), `superadmin@example.com`.

**Verified in a real browser (Playwright/Chromium against the demo database)**
- Full workflow (`flow.js`, 25 steps): student registers through the UI → dashboard recommendations → category filter → save + track + status change → saved/applications pages → history → explanations → assistant answer with sources → notifications → Urdu RTL → student blocked from `/admin` and analytics; organization creates and submits → reviewer starts review and verifies (item still invisible publicly) → super admin approves and publishes → item publicly discoverable → student finds it in the UI → organization notified; no uncaught JS errors.
- All 16 pages for 5 roles load with real data.
- Security/responsive run (`sec.js`, 87 checks): anonymous 401/redirects; CSRF missing/forged token rejected, valid token accepted; student refused manage/publish/analytics/organizations; mass-assigned `role`/`user_id` has no effect; organization sees only its own items and cannot act on others; reviewer rejects through the UI with a recorded note, cannot publish, cannot manage organizations; university admin and UETM reviewer see only their university's items and cannot read or act on others' unpublished items; global reviewer cannot see university-owned items; analytics are role-scoped; bell badge equals the API unread count; API failure shows an error state with retry; new student sees empty states; Urdu assistant replies in Urdu with `dir=rtl`; 375 px width has no horizontal overflow on any page in English or Urdu.
- Not browser-tested: Safari/Firefox (Chromium only), screen readers, slow networks.

**Findings fixed along the way**
- Managed-opportunity list lost its rows after closing the editor; and a reviewer's "pending review" queue dropped an item the moment they started its review (so Verify never appeared). The list now follows the item to its new status.
- Reviewer dashboard probed an organizations endpoint it may not call, logging a 403 on every visit; it now checks the permission first.
- Demo data had no university-owned opportunities, so a university admin's dashboard was empty and the scoping rule could not be demonstrated. The seed now adds 14 university-owned and 3 university-restricted organization opportunities.
- Behind a reverse proxy every client would share one IP, collapsing per-IP rate limits: added opt-in `TRUSTED_PROXY_HOPS` (default 0, so spoofed `X-Forwarded-*` headers are ignored; tested).

**Design decisions to know about**
- Reviewers hold `opportunity.approve` (Phase 6 permission table) but not `opportunity.publish`; only university admins (own university) and super admins publish.
- Organization opportunities open to all universities can only be approved and published by a super admin.
- Production cookies are `Secure` by default; `SESSION_COOKIE_SECURE=false` exists only for plain-HTTP local demos.

**OpenAPI**: `docs/openapi.json` (also served at `GET /api/v1/openapi.json`; regenerate with `flask --app run export-openapi --out ../docs/openapi.json`). It lists every route with authentication, CSRF, role and permission, taken from the real decorators; `test_openapi.py` fails on drift. It does **not** contain per-field request/response schemas or query-parameter lists (see `docs/API.md` and `app/schemas`).

**Deployment files** (`docker/`): Dockerfile (non-root, Gunicorn), `entrypoint.sh` (migrate, `seed-core`, serve; a `scheduler` mode runs the reminder/e-mail/expiry jobs on a loop), `docker-compose.yml` (MySQL 8, web, scheduler, nginx), `nginx.conf`. **Not built or run**: there is no Docker daemon in the development environment. What *was* run: the same migrate → seed-core → Gunicorn sequence in production config against SQLite, including CSRF-protected login and analytics.

**Superseded by the audit milestone below (the "Remaining" list that stood here is done except as noted there).**

## Audit milestone: MySQL, Docker/CI, new modules (branch `feature/web-app-and-seed-data`)
Full detail, bug list and security audit: [AUDIT.md](AUDIT.md); deployment: [DEPLOYMENT.md](DEPLOYMENT.md). Screenshots: `docs/evidence/`.

- [x] Organization profile management (`PATCH /organizations/me`, admin detail/edit, suspend; identity change reopens verification)
- [x] Category management (`/admin/categories`; no delete, immutable slug, only super admin activates/deactivates)
- [x] Role-scoped reports with CSV/Excel export (`/reports`, page `/reports`)
- [x] Streamlit analytics app (`streamlit_app/`)
- [x] Redis-backed shared rate limiting (compose service, warning on `memory://` in production)
- [x] MySQL 8: migrations up/down/up, drift check, seeds, full suite (815 passed), concurrency tests; defects fixed (see AUDIT.md)
- [x] GitHub Actions: SQLite suite, MySQL 8 + Redis suite, Docker build + compose smoke test (all green at 4541a49, run 52466969515)
- [x] Docs: README, API.md, openapi.json, AUDIT.md, DEPLOYMENT.md, e2e README, `.env.example`

**Still open**
- [ ] Live SMTP and live LLM runs; TLS and a real production host; restore rehearsal against production-sized data.
- [ ] Browsers other than Chromium; screen-reader audit.
- [ ] Academic-structure admin screens (API exists); bulk import; CSP header at nginx; dependency CVE scan.
- [ ] Merge to `main` (needs the owner's approval; `main` is still `026c5d0`).
