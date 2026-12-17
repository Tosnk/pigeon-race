#!/usr/bin/env sh
# Compare the running app with the oracle and with the simulator's truth (spec OPS-3).
# Usage: docker compose up -d --build && scripts/check.sh
set -e
cd "$(dirname "$0")/.."
docker compose exec -T app python scripts/check.py "$@"
