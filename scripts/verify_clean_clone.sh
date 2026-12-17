#!/usr/bin/env sh
# What a reviewer does: clone into a fresh folder, build, test, run, check, restart, check again.
# Usage: scripts/verify_clean_clone.sh [repo-url-or-path] [work-dir]
set -e
SRC=${1:-$(cd "$(dirname "$0")/.." && pwd)}
DIR=${2:-$(mktemp -d)/pigeon-clean}
git clone -q "$SRC" "$DIR"
cd "$DIR"
echo "== clone: $DIR @ $(git rev-parse --short HEAD)"
docker compose up -d --build
echo "== pytest"; docker compose run --rm app pytest -q
echo "== check"; scripts/check.sh
echo "== persistence"; scripts/persistence.sh
echo "== check after restart"; scripts/check.sh | tail -1
docker compose down -v
echo "CLEAN CLONE OK"
