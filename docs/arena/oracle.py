#!/usr/bin/env python3
"""Reference oracle for the decided rules R1-R8 (docs/architecture.md, docs/arena/prompts/rules.md).

Not the app: a small, slow, obviously-correct model used to compute expected results for
scenario fixtures. The app's core must agree with it on every fixture in docs/arena/scenarios/.

  python3 docs/arena/oracle.py docs/arena/scenarios/*.json      # check fixtures
"""
import itertools, json, sys
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

TIMER_TYPES = {"arrival", "power_on", "clock_check"}


def ts(s):
    """ISO 8601 UTC -> exact seconds since epoch as Fraction."""
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return Fraction(int(d.timestamp() * 1_000_000), 1_000_000)


def dedupe(events):
    """R2: first received copy wins."""
    seen, out = set(), []
    for e in events:
        t = e.get("type")
        if t in TIMER_TYPES:
            key = ("t", e["timer_id"], e["seq"])
        elif t == "race":
            key = ("race", e["race_id"])
        elif t == "ring_replaced":
            key = ("ring", e["old_ring"], e["new_ring"])
        else:
            continue
        if key not in seen:
            seen.add(key)
            out.append(e)
    return out


def true_times(timer_events):
    """R4: map seq -> true time (Fraction) or None (unknown) for one timer's events."""
    evs = sorted(timer_events, key=lambda e: e["seq"])
    segments, cur = [], []
    for e in evs:
        if e["type"] == "power_on":
            segments.append(cur)
            cur = [e]
        else:
            cur.append(e)
    segments.append(cur)
    out = {}
    for i, seg in enumerate(segments):
        checks = [e for e in seg if e["type"] == "clock_check"]
        if i > 0:
            off = None
            if checks:
                c = max(checks, key=lambda e: e["seq"])
                off = ts(c["true_time"]) - ts(c["clock"])
            for e in seg:
                out[e["seq"]] = None if off is None else ts(e["clock"]) + off
        else:
            nonzero = [c for c in checks if ts(c["true_time"]) != ts(c["clock"])]
            first_bad = min(nonzero, key=lambda e: e["seq"]) if nonzero else None
            for e in seg:
                if first_bad is None:
                    out[e["seq"]] = ts(e["clock"])          # clock correct until first power cut
                elif e["seq"] < first_bad["seq"]:
                    out[e["seq"]] = None                    # a power_on we have not seen may lie before it
                else:
                    c = max((x for x in nonzero if x["seq"] <= e["seq"]), key=lambda x: x["seq"])
                    out[e["seq"]] = ts(e["clock"]) + ts(c["true_time"]) - ts(c["clock"])
    return out


def ring_components(events):
    """R5: undirected union-find over ring_replaced."""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for e in events:
        if e["type"] == "ring_replaced":
            a, b = find(e["old_ring"]), find(e["new_ring"])
            if a != b:
                parent[a] = b
    return find


def results(events, race_id):
    """Returns None for an unknown race (404), else the results list."""
    events = dedupe(events)
    race = next((e for e in events if e["type"] == "race" and e["race_id"] == race_id), None)
    if race is None:
        return None
    release = ts(race["release_at"])
    entries = {}
    for en in race["entries"]:
        entries.setdefault(en["ring"], en["loft_id"])
    lofts = set(race["distances_m"])
    find = ring_components(events)
    comp_entries = {}
    for ring in entries:
        comp_entries.setdefault(find(ring), []).append(ring)

    timers = {}
    for e in events:
        if e["type"] in TIMER_TYPES:
            timers.setdefault(e["timer_id"], []).append(e)
    tt = {tid: true_times(evs) for tid, evs in timers.items()}

    def owner(e):
        """Entered ring this arrival belongs to, or None."""
        if e.get("race_id") != race_id:
            return None
        rings = comp_entries.get(find(e["ring"]), [])
        return rings[0] if len(rings) == 1 else None

    # R3: timer -> loft
    loft_of = {tid: tid for tid in timers if tid in lofts}
    free_timers = sorted(t for t in timers if t not in loft_of)
    free_lofts = sorted(lofts - set(loft_of.values()))
    if free_timers and free_lofts:
        def score(t, loft):
            birds = {owner(e) for e in timers[t] if e["type"] == "arrival"
                     and tt[t][e["seq"]] is not None and tt[t][e["seq"]] > release}
            return sum(1 for b in birds if b and entries[b] == loft)
        best, best_s = None, -1
        k = min(len(free_timers), len(free_lofts))
        for ts_ in itertools.combinations(free_timers, k):
            for ls in itertools.permutations(free_lofts, k):
                s = sum(score(t, l) for t, l in zip(ts_, ls))
                if s > best_s:
                    best, best_s = list(zip(ts_, ls)), s
        loft_of.update(dict(best))

    out = []
    for ring, loft in entries.items():
        if loft not in race["distances_m"]:
            continue
        own = sorted((e for tid, evs in timers.items() if loft_of.get(tid) == loft for e in evs),
                     key=lambda e: (e["timer_id"], e["seq"]))
        flight = None
        for i, e in enumerate(own):
            if e["type"] != "arrival" or owner(e) != ring:
                continue
            t = tt[e["timer_id"]][e["seq"]]
            if t is None:
                later = [tt[x["timer_id"]][x["seq"]] for x in own[i + 1:] if x["timer_id"] == e["timer_id"]]
                if any(v is not None and v <= release for v in later):
                    continue
                break
            if t <= release:
                continue
            flight = t - release
            break
        if flight is None:
            continue
        exact = Fraction(race["distances_m"][loft]) * 60 / flight
        out.append((exact, ring))
    out.sort(key=lambda x: (-x[0], x[1]))
    return [{"ring": r, "speed_m_per_min": float(
        (Decimal(s.numerator) / Decimal(s.denominator)).quantize(Decimal("0.01"), ROUND_HALF_UP))} for s, r in out]


def main(paths):
    bad = 0
    for p in paths:
        sc = json.load(open(p))
        got = results(sc["events"], sc["race_id"])
        ok = got == sc["expected"]
        bad += not ok
        print(("ok  " if ok else "FAIL"), p, "" if ok else f"\n  got      {got}\n  expected {sc['expected']}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
