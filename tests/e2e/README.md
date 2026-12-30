# Browser end-to-end scripts (Playwright, Chromium)

Not part of `pytest` (they need a running server and Playwright). They run against the **demo database**:

```bash
cd backend
export DATABASE_URL=sqlite:///e2e.db SECRET_KEY=dev-only-not-secret FLASK_ENV=development
# the login limiter (10/min) is correct; raise it only for this test server:
export RATELIMIT_LOGIN="200 per minute" RATELIMIT_REGISTER="200 per hour"
flask --app run db upgrade && flask --app run seed-core && flask --app run seed-demo
flask --app run run -p 5055 &
cd ../tests/e2e && npm i playwright && mkdir -p shots
node flow.js shots   # student -> organization -> reviewer -> super admin -> student (21 checks)
node e2e.js shots    # 16 pages x 5 roles, console/network errors
node ui2.js shots    # 51 checks: organization profile, categories, organizations table, reports/exports, EN/UR/375px
node sec.js shots    # 87 checks: authz, CSRF, scoping, empty/error states, Urdu RTL, 375px overflow
```
`flow.js` and `sec.js` mutate demo data (approve/reject items): rebuild a fresh database before running them twice. Export previews are rate limited (30/hour per address), so rebuild/restart the server between many repeated `ui2.js` runs.
The expected console noise is one 401 from `/auth/me` on the login page (the "am I signed in?" probe).
