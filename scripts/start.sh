#!/usr/bin/env bash
set -euo pipefail

# Standalone Docker and Render use one command. Railway runs these in separate phases.
bash scripts/prepare-db.sh
exec bash scripts/serve.sh
