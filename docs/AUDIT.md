# EduPath audit and verification report

Branch `feature/web-app-and-seed-data`. Every figure below was produced by running the thing it describes; anything
not run is listed under "Not verified". Earlier reports (722 tests, 25 workflow steps, a5efa49) were not trusted: the
suite, browser scripts and migrations were re-run from scratch.

## 1. Gap analysis

### Completed and verified
| Area | Evidence |
|---|---|
| Data model, migrations (8), seed-core / seed-demo | Fresh install, full downgrade to base, upgrade again, `flask db check` clean, seed + repeat-run on **MySQL 8.0.46** and in CI on `mysql:8.0` |
| Auth, RBAC, university isolation | `test_rbac_matrix.py` (generated from the OpenAPI auth metadata: every non-public operation refuses anonymous callers and every role outside its allowed set, plus a golden `rbac_policy.json` that fails if any role's permissions drift) |
| Opportunity workflow, review history, audit log | Service/API tests; two-way concurrency tests on MySQL (see bugs) |
| Recommendation engine + API, assistant, saved, tracker, notifications | 135 engine tests + API tests; tracker is always "self-reported", no submit endpoint exists (a test scans the routes) |
| Organization profile management (new) | 13 tests; browser (`ui2.js`) |
| Category management (new) | tests + browser; no delete, slug immutable, only super admin toggles `is_active` |
| Reports and CSV/Excel exports (new) | 25 tests: scoping per role, formula-injection, truncation signal, audit, rate limit |
| Streamlit analytics app (new) | 12 tests (client against the real API, UI via `streamlit.testing`), plus run in Chromium: sign-in, 9 KPIs, charts, CSV download, 0 exceptions |
| Web frontend (16 pages, 5 roles, EN/UR/RTL, 375px) | Chromium: `e2e.js` 16 pages, `flow.js` 21 checks, `sec.js` 87 checks, `ui2.js` 51 checks, all on a freshly rebuilt demo database |
| Redis-shared rate limiting | Test with a live Redis (second app instance sees the first one's attempts; memory:// does not); 4 Gunicorn workers locally; **3 workers behind nginx in CI** (first 429 at attempt 11 of a 10/minute limit) |
| Docker image, compose stack, nginx, Gunicorn, scheduler | **GitHub Actions run 52466969515**: image built; MySQL, Redis, web, scheduler healthy; nginx serves health; CSRF enforced; real super-admin sign-in and CSV export through nginx; `seed-demo` refused in production |

### Implemented but not adequately verified (cannot be verified here)
- Live SMTP delivery (only a fake sender), a live LLM provider (only the rule-based assistant and a mock), TLS termination.
- Browsers other than Chromium; screen readers; slow networks.
- Load behaviour with real-world data volumes (search uses `LIKE`; relevance ranking scores the 500 newest matches).
- Backups and recovery have a written procedure (docs/DEPLOYMENT.md) that was not rehearsed against a production database.

### Missing / known gaps
- Academic-structure admin screens (the API exists); CSV/Excel **import**; password-reset e-mail needs real SMTP.
- Streamlit app has no role-specific drill-down beyond what `/analytics/overview` and `/reports` return.
- No dependency vulnerability scan (`pip-audit`) was run; no external penetration test.

## 2. Bugs found and fixed in this milestone (each has a regression test)
1. **Two simultaneous workflow actions on one opportunity both succeeded** (two history rows, a publish could race a reject). Found only by real-MySQL concurrency tests. Fixed with a row lock (`SELECT ... FOR UPDATE`) on edit, delete and every transition.
2. **Two simultaneous sign-ups with one e-mail returned HTTP 500**; now 409 `email_taken` (the unique index decides).
3. **MySQL `DATETIME` has whole-second precision**: rows written in the same second tied, so "most recently updated" and history order were arbitrary. All timestamps are now `DATETIME(6)` (migration `b7c9d1e3f5a6`, verified on a populated MySQL database, reversible) and orderings carry an id tie-breaker.
4. **Initial migration could not be downgraded on MySQL** (index needed by a foreign key, error 1553); fixed.
5. **`seed-demo` read stale rows on MySQL** (REPEATABLE READ snapshot); fixed.
6. **`redis` was added to the wrong requirements file**, so the Docker image would have lacked it (the image installs `backend/requirements.txt`).
7. **Reports page showed English date-field names in Urdu**; translated.
8. Test-suite defects (no assertion weakened): a module-scoped fixture and a per-test app shared one MySQL database and deadlocked on metadata locks; CHECK violations arrive as `OperationalError 3819` on MySQL; one browser-script selector matched static text and raced the data.
9. CI workflow mistakes caught by the first real runs (exit-code assumption, wrong working directory for `docker exec`); both fixed in the workflow.

## 3. Security audit
| Topic | Finding |
|---|---|
| Passwords | Hashed (werkzeug); strength rule at registration (`schemas/auth.py`); login rate limited (10/min); one message for unknown e-mail and wrong password; the account locks after repeated failures (the 423 "locked" reply does reveal that the account exists: accepted trade-off); password reset does not reveal whether an e-mail exists (tested) |
| RBAC | Enforced in the API for every route; frontend hiding is cosmetic. Matrix test + golden policy (section 1). Reviewers can approve but not publish; org items open to all universities need a super admin |
| University / organization isolation | Every list and detail query goes through `scope_clause`; another tenant's id returns 404 (existence not leaked); mass-assignment of `role`/`user_id` is ignored or rejected |
| CSRF | On in development and production (`X-CSRFToken`); missing and forged tokens rejected (browser `sec.js`, and 400 through nginx in CI) |
| Sessions / cookies | HttpOnly, SameSite; `Secure` by default in production (`SESSION_COOKIE_SECURE=false` exists only for plain-HTTP demos) |
| Proxy trust | `TRUSTED_PROXY_HOPS` default 0 ignores spoofed `X-Forwarded-*`; compose sets 1 and nginx overwrites the header; CI shows varying `X-Forwarded-For` does not evade the limit |
| Rate limiting | Login, register, reset, assistant, exports; shared Redis store in compose; a warning is logged if production runs on `memory://` |
| Injection | SQLAlchemy parameterized queries; `LIKE` wildcards escaped; Pydantic validation with `extra=forbid` on write bodies |
| XSS | Frontend escapes all API data (`esc()`); a test greps the page scripts for unescaped insertion; CSV/XLSX cells starting `= + - @` are neutralised |
| Exports | Role-scoped, `Cache-Control: no-store`, `nosniff`, row cap with a visible truncation header, audited without row data; student-level data only aggregated |
| Secrets | Compose refuses to start without `SECRET_KEY` and DB passwords; demo password is public and `seed-demo` refuses production; nothing secret is committed (the CI file contains throw-away passwords for ephemeral service containers) |
| Audit log | Workflow transitions, category/organization changes, exports, auth events; note text never logged |
Not done: dependency CVE scan, external penetration test, HTTP security headers beyond `nosniff` on exports (add a CSP at nginx before going public).

## 4. Test results (final)
| Suite | Result |
|---|---|
| SQLite, warnings as errors | **808 passed, 7 skipped** (6 concurrency tests need MySQL, 1 needs Redis; they are skipped only when those are absent) |
| MySQL 8.0.46 + Redis, `pytest -n 2`, warnings as errors, clean databases | **815 passed, 0 failed, 0 errors, 0 skipped**, 6 m 27 s, exits normally, 0 connections left open |
| Concurrency tests, 5 consecutive runs | 6/6 passed each time; without the row lock the review race fails 3/3 |
| GitHub Actions run 52466969515 (commit 4541a49) | SQLite, MySQL 8 + Redis and Docker jobs all **success** |
| Browser (Chromium, fresh demo DB) | pages 16/16, flow 21/21, security 87/87, management/reports 51/51 (+ Streamlit run) |
