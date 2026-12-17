#!/usr/bin/env bash
set -euo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"
alembic upgrade head
PYTHONPATH=. python scripts/bootstrap_conformance_agent.py
