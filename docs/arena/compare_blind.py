"""Compare independent worker implementations (raw/p6-blind.json) with the fixtures.

The worker code is untrusted. Run it only without network and without write access:
  docker run --rm --network none --read-only --cap-drop ALL --user 1000 --memory 512m \
    -v "$PWD:/repo:ro" --entrypoint python pigeon-race-app /repo/docs/arena/compare_blind.py
"""
import collections
import copy
import json
import pathlib
import signal

HERE = pathlib.Path(__file__).resolve().parent


def norm(r):
    return None if r is None else [(x["ring"], round(float(x["speed_m_per_min"]), 2)) for x in r]


def timeout(*_):
    raise TimeoutError


def main():
    signal.signal(signal.SIGALRM, timeout)
    fixtures = [(f.stem, json.loads(f.read_text())) for f in sorted((HERE / "scenarios").glob("*.json"))]
    differ, used = collections.defaultdict(list), 0
    for row in json.loads((HERE / "raw" / "p6-blind.json").read_text())["rows"]:
        if row["status"] != "answered":
            continue
        used += 1
        ns, agree = {}, 0
        exec(json.loads(row["answer"]["answer"], strict=False)["code"], ns)
        for name, sc in fixtures:
            signal.alarm(3)
            try:
                got = norm(ns["results"](copy.deepcopy(sc["events"]), sc["race_id"]))
            except Exception as e:  # noqa: BLE001
                got = repr(e)
            signal.alarm(0)
            if got == norm(sc["expected"]):
                agree += 1
            else:
                differ[name].append(str(got))
        print(f"implementation {row['index']}: agrees on {agree} of {len(fixtures)}")
    print("\nfixtures where implementations differ from the oracle:")
    for name, got in sorted(differ.items(), key=lambda x: -len(x[1])):
        print(f"  {len(got)}/{used} {name}")


if __name__ == "__main__":
    main()
