# Deploying EduPath

Verified path: Docker Compose with MySQL 8, Redis, Gunicorn (3 workers), a scheduler container and nginx. GitHub Actions
(`.github/workflows/ci.yml`) builds the image and runs this exact stack on every push; see the latest run before
relying on a commit. A real production host (TLS, domain, SMTP, backups) has **not** been exercised.

## 1. Configure
```bash
cp .env.example .env
# set at least:
#   SECRET_KEY            long random string (openssl rand -hex 32)
#   MYSQL_PASSWORD, MYSQL_ROOT_PASSWORD
#   TRUSTED_PROXY_HOPS=1  (compose already sets it for the nginx hop)
# compose refuses to start if SECRET_KEY or the database passwords are missing.
```
Production defaults you should not change: `FLASK_ENV=production`, Secure cookies, CSRF on, shared rate-limit store
(`RATELIMIT_STORAGE_URI=redis://redis:6379/0`). For a plain-HTTP trial on one machine only, add `SESSION_COOKIE_SECURE=false`.
Optional: `MAIL_ENABLED`, `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_USE_TLS` (notification e-mail, never tried against a live server), `LLM_PROVIDER/LLM_API_KEY/LLM_MODEL`
(off by default; the rule-based assistant needs no key), `APP_TIMEZONE` (default `Asia/Karachi`), `RATELIMIT_*`.

## 2. Start
```bash
docker compose --env-file .env -f docker/docker-compose.yml up -d --build
curl http://localhost:8080/api/v1/health          # {"data":{"status":"ok"},"success":true}
docker compose -f docker/docker-compose.yml exec -w /app/backend -e PYTHONPATH=/app/backend:/app \
  -e EDUPATH_ADMIN_PASSWORD='choose-a-strong-one' web flask --app run create-superadmin --email you@example.com
```
The web container runs `flask db upgrade` and `seed-core` (idempotent) before Gunicorn starts. **Do not** run `seed-demo`
in production: it refuses unless forced, and its password is public.
Terminate TLS in front of nginx (enable the 443 block in `docker/nginx.conf`, or use a load balancer) and add a
Content-Security-Policy header there.

## 3. Upgrades and migrations
1. Back up (section 4). 2. `git pull` the release, `docker compose ... up -d --build`. The web container applies new migrations on start.
3. Roll back an upgrade: restore the backup (preferred). `flask db downgrade <rev>` works for every revision (tested on MySQL) but MySQL DDL is not transactional, so a failed migration can leave a half-applied change; never downgrade on production data without a backup.
Revision `b7c9d1e3f5a6` rewrites every timestamp column to `DATETIME(6)`; on a large database run it in a quiet period.

## 4. Backups and recovery
```bash
# nightly, off the host
docker compose -f docker/docker-compose.yml exec -T db sh -c 'mysqldump --single-transaction --routines -uroot -p"$MYSQL_ROOT_PASSWORD" edupath' | gzip > edupath-$(date +%F).sql.gz
# restore into an empty database
gunzip -c edupath-YYYY-MM-DD.sql.gz | docker compose -f docker/docker-compose.yml exec -T db sh -c 'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" edupath'
```
Redis holds only rate-limit counters (no persistence needed). After a restore, run `flask --app run db upgrade` and `db check`.
Rehearse a restore on a copy before you need it: this procedure has not been exercised against production data.

## 5. Scheduler
The `scheduler` container loops: e-mails every 5 minutes (`SCHEDULER_INTERVAL_SECONDS`), deadline reminders and opportunity expiry once a day. All jobs are safe to repeat (`flask send-deadline-reminders`, `send-notification-emails`, `expire-opportunities`). Its health check watches a heartbeat file; `docker compose ps` shows `healthy`.

## 6. Streamlit analytics (optional, separate process)
`pip install -r streamlit_app/requirements.txt && EDUPATH_API_URL=https://your-host streamlit run streamlit_app/app.py`. Staff accounts only; it reads the API, never the database. Serve it behind HTTPS.

## 7. Troubleshooting
| Symptom | Check |
|---|---|
| `web` exits at start | `docker compose logs web`: missing `SECRET_KEY`/DB password, or MySQL not yet healthy |
| Login works then session vanishes over http | production cookies are Secure; use HTTPS or `SESSION_COOKIE_SECURE=false` for a local trial |
| 429 for everyone behind a proxy | `TRUSTED_PROXY_HOPS` is 0, so all users share the proxy's address; set it to the number of proxies |
| Limits seem multiplied by the worker count | log says `RATELIMIT_STORAGE_URI is memory://`: point it at Redis |
| Deadlines off by a day | `APP_TIMEZONE` (deadlines are calendar dates in that zone) |
| Reminders/e-mails not sent | scheduler `unhealthy`/restarting; `MAIL_*` settings; `flask send-notification-emails` by hand shows the error |
| Migration error on MySQL < 8.0.16 | CHECK constraints are ignored/unsupported; use 8.0.16 or later |
| Expired items still `published` | scheduler not running; run `flask expire-opportunities` (search already hides them by deadline) |
