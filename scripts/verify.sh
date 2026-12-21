#!/usr/bin/env sh
# The one command that proves the repo works. For people and AI agents. Needs only Docker.
# It uses a separate compose project (own volumes, random host port), so a running season is not touched.
# Exit code 0 and the last line "VERIFY OK" mean every check passed.
set -e
cd "$(dirname "$0")/.."
export COMPOSE_PROJECT_NAME="pigeon-verify-$$" APP_PORT=0
trap 'docker compose down -v --rmi local >/dev/null 2>&1' EXIT
trap 'exit 130' INT TERM
echo "== 1/5 build and start"; docker compose up -d --build
echo "== 2/5 tests"; docker compose exec -T app pytest -q
echo "== 3/5 running app against the oracle and the simulator's truth"; scripts/check.sh
echo "== 4/5 foreign scenarios while the simulator runs"; docker compose exec -T app python scripts/foreign_scenarios.py
echo "== 5/5 data survives down and up"; scripts/persistence.sh
echo "VERIFY OK"
