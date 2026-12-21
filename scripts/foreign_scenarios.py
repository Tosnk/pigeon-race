"""Runs inside the app container. Acts like an external reviewer (spec SIM-5, OPS-6).

Posts every fixture over HTTP into the RUNNING app while the simulator is sending too, then compares
GET /races/{id}/results with the fixture's expected answer. Fixtures reuse the same ids, so each one
gets its own prefix; the first is posted unchanged, with ordinary ids such as L1 and UA-26-0001.
This writes test races into the database: use it on a throwaway stack (scripts/verify.sh does).
"""
import json
import pathlib
import sys
import urllib.parse
import urllib.request

APP = "http://localhost:8000"
FIXTURES = sorted((pathlib.Path(__file__).resolve().parent.parent / "docs/arena/scenarios").glob("*.json"))
ID_KEYS = ("race_id", "timer_id", "ring", "old_ring", "new_ring", "loft_id")


def prefixed(v, p):
    if isinstance(v, list):
        return [prefixed(x, p) for x in v]
    if not isinstance(v, dict):
        return v
    out = {}
    for k, x in v.items():
        if k in ID_KEYS:
            out[k] = p + str(x)
        elif k == "distances_m":
            out[k] = {p + str(lo): m for lo, m in x.items()}
        else:
            out[k] = prefixed(x, p)
    return out


def main():
    bad = []
    for n, f in enumerate(FIXTURES):
        sc, p = json.loads(f.read_text()), "" if n == 0 else f"X{n}-"
        for e in prefixed(sc["events"], p):
            req = urllib.request.Request(APP + "/events", json.dumps(e).encode(), {"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=10).read()  # any non-2xx raises
        url = f"{APP}/races/{urllib.parse.quote(p + sc['race_id'], safe='')}/results"
        got = json.loads(urllib.request.urlopen(url, timeout=30).read())
        if got != prefixed(sc["expected"], p):
            bad.append(f"{f.stem}: got {got}, expected {sc['expected']}")
    print(f"foreign scenarios posted into the running stack: {len(FIXTURES)}, wrong: {len(bad)}")
    for b in bad:
        print("  " + b)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
