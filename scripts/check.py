"""Runs inside the app container (scripts/check.sh). Spec OPS-3.

1. Implementation: GET /races/{id}/results equals docs/arena/oracle.py run on the exact events the
   simulator sent (in the same order).
2. Rules: every published speed equals the simulator's true speed; a bird may be missing only if
   the simulator marked it unknowable.
3. Dispute: the deliberately broken timers carry the expected clock-audit flags.
"""
import json
import pathlib
import sys
import time
import urllib.request
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "docs" / "arena"))
import oracle  # noqa: E402

APP = "http://localhost:8000"
SHARED = pathlib.Path("/shared")


def get(path):
    with urllib.request.urlopen(APP + path, timeout=30) as r:
        return json.loads(r.read())


def main():
    deadline = time.time() + 300
    while True:
        try:
            truth = json.loads((SHARED / "truth.json").read_text())
            if truth.get("season_complete"):
                break
        except (FileNotFoundError, ValueError):
            pass
        if time.time() > deadline:
            sys.exit("simulator has not finished sending the season (waited 300 s)")
        print("waiting for the simulator to finish the season...", flush=True)
        time.sleep(5)
    sent = json.loads((SHARED / "sent.json").read_text())
    failures, rows = [], []
    for race_id in truth["complete_races"]:
        tr = truth["races"][race_id]
        app = get(f"/races/{race_id}/results")
        orc = oracle.results(sent, race_id)
        same = app == orc
        if not same:
            failures.append(f"{race_id}: app {app} != oracle {orc}")
        published = {r["ring"]: r["speed_m_per_min"] for r in app}
        wrong = [r for r, v in published.items()
                 if r not in tr["true_speeds"] or Decimal(str(v)) != Decimal(tr["true_speeds"][r])]
        missing = [r for r in tr["true_speeds"] if r not in published and r not in tr["unknowable"]]
        if wrong:
            failures.append(f"{race_id}: published speed differs from truth for {wrong}")
        if missing:
            failures.append(f"{race_id}: knowable birds missing {missing}")
        rows.append((race_id, len(published), len(tr["true_speeds"]), len(tr["unknowable"]), same, not wrong and not missing))
    for timer, codes in truth["expected_flags"].items():
        got = {f["code"] for f in get(f"/timers/{timer}/clock-audit")["flags"]}
        ok = set(codes) <= got
        rows.append((f"audit {timer}", ",".join(codes), "", "", ok, ok))
        if not ok:
            failures.append(f"audit {timer}: expected {codes}, got {sorted(got)}")

    print(f"{'race / check':22} {'published':>9} {'true':>5} {'unknowable':>10}  =oracle  =truth")
    for r in rows:
        print(f"{r[0]:22} {str(r[1]):>9} {str(r[2]):>5} {str(r[3]):>10}  {'ok' if r[4] else 'FAIL':7} {'ok' if r[5] else 'FAIL'}")
    print(f"\nevents sent by simulator: {len(sent)}; races checked: {len(truth['complete_races'])}; "
          f"faults injected: {', '.join(truth['faults'])}")
    if failures:
        print("\nFAILED:\n  " + "\n  ".join(failures))
        sys.exit(1)
    print("\nALL CHECKS PASSED")


if __name__ == "__main__":
    main()
