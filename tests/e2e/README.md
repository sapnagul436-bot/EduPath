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
node flow.js shots   # student -> organization -> reviewer -> super admin -> student, 25 steps
node e2e.js shots    # 16 pages x 5 roles, console/network errors
node sec.js shots    # 87 checks: authz, CSRF, scoping, empty/error states, Urdu RTL, 375px overflow
```
`sec.js` mutates demo data (approves/rejects items): rebuild a fresh database before running it twice.
The expected console noise is one 401 from `/auth/me` on the login page (the "am I signed in?" probe).
