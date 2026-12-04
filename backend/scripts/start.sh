#!/bin/sh
# Container entrypoint: apply database migrations, then start the API.
set -e
if [ "${AUTO_CREATE_SCHEMA:-false}" != "true" ]; then
  alembic upgrade head
fi
# One worker on purpose: bulk jobs run in-process and resume after restarts.
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8080}" --workers 1 \
  --proxy-headers --forwarded-allow-ips="*"
