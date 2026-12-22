#!/bin/sh
set -e
cd /app
case "$1" in
  web)
    alembic upgrade head
    exec uvicorn backroom.main:app --host 0.0.0.0 --port 8080 --proxy-headers --forwarded-allow-ips="*"
    ;;
  worker)
    exec python -m backroom.worker
    ;;
  migrate)
    exec alembic upgrade head
    ;;
  demo)
    # Fills an empty Backroom with the fictional Halcyon Foods company. Refuses if anyone has signed up.
    alembic upgrade head
    shift
    exec python -m backroom.demo "$@"
    ;;
  *)
    exec "$@"
    ;;
esac
