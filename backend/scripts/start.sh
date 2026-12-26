#!/bin/sh
set -eu

echo "[startup] Applying Alembic database migrations..."
if ! alembic upgrade head; then
    echo "[startup] ERROR: Alembic database migration failed. Refusing to start Uvicorn." >&2
    exit 1
fi

echo "[startup] Running idempotent database seed initialization..."
if ! python -m app.db.seed; then
    echo "[startup] ERROR: Database seed initialization failed. Refusing to start Uvicorn." >&2
    exit 1
fi

echo "[startup] Database initialization complete. Starting Uvicorn on port ${PORT:-8000}..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
