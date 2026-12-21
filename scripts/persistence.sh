#!/usr/bin/env sh
# Spec OPS-4 / ING-6: results survive `docker compose down` + `up`.
# The stack comes back WITHOUT the simulator first, so the data can only come from the volume.
set -e
cd "$(dirname "$0")/.."
snap() {
  docker compose exec -T app python -c '
import json, urllib.request
get = lambda p: json.loads(urllib.request.urlopen("http://localhost:8000" + p).read())
races = sorted(r["race_id"] for r in get("/races"))
print(json.dumps({r: get(f"/races/{r}/results") for r in races}, sort_keys=True))'
}
wait_app() {
  for i in $(seq 1 60); do
    if docker compose exec -T app python -c 'import urllib.request; urllib.request.urlopen("http://localhost:8000/health")' >/dev/null 2>&1; then return 0; fi
    sleep 2
  done
  echo "app did not become healthy"; exit 1
}
before=$(mktemp); after=$(mktemp)
docker compose stop simulator   # so the snapshot never catches a half-sent race
snap > "$before"
docker compose down
docker compose up -d db app
wait_app
snap > "$after"
# every race seen before must have identical results now (new live races may only be added later)
docker compose exec -T app python -c '
import json, sys
b, a = json.loads(sys.argv[1]), json.loads(sys.argv[2])
bad = [r for r in b if a.get(r) != b[r]]
print(f"races before: {len(b)}, after restart (simulator not running): {len(a)}, changed: {len(bad)}")
sys.exit(1 if bad or not b else 0)' "$(cat "$before")" "$(cat "$after")"
docker compose up -d
echo "PERSISTENCE OK"
