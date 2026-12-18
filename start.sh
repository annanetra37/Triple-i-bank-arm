#!/bin/sh
# Starts the right part of the toolkit for this Railway service.
# Set EMT_ROLE (api, web, worker or nightly) to choose; otherwise it is read from the service name.
set -e

role="${EMT_ROLE:-}"
if [ -z "$role" ]; then
  name=$(printf '%s' "${RAILWAY_SERVICE_NAME:-api}" | tr '[:upper:]' '[:lower:]')
  case "$name" in
    *web*|*front*)             role=web ;;
    *worker*)                 role=worker ;;
    *nightly*|*cron*|*backup*) role=nightly ;;
    *)                        role=api ;;
  esac
fi
echo "Starting the toolkit as: $role (service: ${RAILWAY_SERVICE_NAME:-local})"

case "$role" in
  web)
    cd /app/web
    exec node server.mjs
    ;;
  worker)
    cd /app/api
    exec python -m app.worker
    ;;
  nightly)
    cd /app/api
    exec python -m app.nightly
    ;;
  api)
    cd /app/api
    # Migrations need the database owner. With a restricted DATABASE_URL, set MIGRATION_DATABASE_URL.
    if [ -n "${MIGRATION_DATABASE_URL:-}" ]; then
      DATABASE_URL="$MIGRATION_DATABASE_URL" python -m alembic upgrade head
      DATABASE_URL="$MIGRATION_DATABASE_URL" python -m app.seed
    else
      python -m alembic upgrade head
      python -m app.seed
    fi
    exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips='*'
    ;;
  *)
    echo "Unknown EMT_ROLE '$role'. Use api, web, worker or nightly." >&2
    exit 1
    ;;
esac
