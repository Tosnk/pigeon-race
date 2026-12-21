#!/usr/bin/env sh
# What a reviewer does: clone into a fresh folder and run every check there.
# Usage: scripts/verify_clean_clone.sh [repo-url-or-path] [work-dir]
set -e
SRC=${1:-$(cd "$(dirname "$0")/.." && pwd)}
DIR=${2:-$(mktemp -d)/pigeon-clean}
git clone -q "$SRC" "$DIR"
cd "$DIR"
echo "== clone: $DIR @ $(git rev-parse --short HEAD)"
scripts/verify.sh
echo "CLEAN CLONE OK"
