#!/usr/bin/env bash
set -euo pipefail

# Check PostgreSQL and the schema once before serving (see app/main.py lifespan).
# Must stay below railway.json's healthcheckTimeout.
export STARTUP_READINESS_TIMEOUT_SECONDS="${STARTUP_READINESS_TIMEOUT_SECONDS:-90}"

# One verifier process owns a run's observation history and boot ID.
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1 --no-proxy-headers
