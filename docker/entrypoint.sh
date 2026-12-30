#!/bin/sh
# web       : apply migrations, load core data (roles, permissions, categories - idempotent), start Gunicorn
# scheduler : loop running the reminder and e-mail jobs (both are safe to run repeatedly)
set -eu
cd /app/backend
export PYTHONPATH=/app/backend:/app

case "${1:-web}" in
  web)
    flask --app run db upgrade
    flask --app run seed-core
    exec gunicorn run:app --bind "0.0.0.0:${PORT:-8000}" --workers "${WEB_CONCURRENCY:-3}" --access-logfile - --timeout 60
    ;;
  scheduler)
    last_day=""
    while true; do
      touch /tmp/scheduler.heartbeat   # the container health check looks at this file
      flask --app run send-notification-emails || true
      day=$(date +%Y-%m-%d)
      if [ "$day" != "$last_day" ]; then
        flask --app run send-deadline-reminders || true
        flask --app run expire-opportunities || true
        last_day="$day"
      fi
      sleep "${SCHEDULER_INTERVAL_SECONDS:-300}"
    done
    ;;
  *)
    exec "$@"
    ;;
esac
