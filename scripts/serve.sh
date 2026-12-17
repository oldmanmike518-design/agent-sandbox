#!/usr/bin/env bash
set -euo pipefail

# One verifier process owns a run's observation history and boot ID.
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1 --no-proxy-headers
