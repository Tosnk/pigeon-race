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
            key = ("ring",) + tuple(sorted((e["old_ring"], e["new_ring"])))  # undirected link
        else:
            continue
        if key not in seen:
            seen.add(key)
            out.append(e)
    return out


def true_times(timer_events):
    """R4: map seq -> true time (Fraction) or None (unknown) for one timer's events.

    A timer's events are split into segments at each power_on (by seq). Inside a segment the
    clock_checks are check points (seq, offset); segment 0 also has an implicit check point
    with offset 0 at its start (the clock is correct until the first power cut). The clock runs
    at the correct rate, so two neighbouring check points with different offsets prove a reset
    whose power_on has not arrived: events between them are unknown. Events before the first
    check point use its offset, events after the last one use its offset. A reset segment with
    no check point is unknown entirely.
    """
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
        cps = [(e["seq"], ts(e["true_time"]) - ts(e["clock"])) for e in seg if e["type"] == "clock_check"]
        if i == 0:
            cps = [(float("-inf"), Fraction(0))] + cps
        for e in seg:
            s = e["seq"]
            if not cps:
                off = None
            elif s < cps[0][0]:
                off = cps[0][1]
            elif s >= cps[-1][0]:
                off = cps[-1][1]
            else:
                j = max(k for k, cp in enumerate(cps) if cp[0] <= s)
                off = cps[j][1] if cps[j][1] == cps[j + 1][1] else None
            out[s] = None if off is None else ts(e["clock"]) + off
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

    timers = {}
    for e in events:
        if e["type"] in TIMER_TYPES:
            timers.setdefault(e["timer_id"], []).append(e)
    tt = {tid: true_times(evs) for tid, evs in timers.items()}

    def owner(e, race=race):
        """Entered ring this arrival belongs to in `race`, or None. A literal match wins (R5)."""
        if e.get("race_id") != race["race_id"]:
            return None
        entered = {en["ring"] for en in race["entries"]}
        if e["ring"] in entered:
            return e["ring"]
        same_bird = [r for r in entered if find(r) == find(e["ring"])]
        return same_bird[0] if len(same_bird) == 1 else None

    # R3: timer -> loft. Identity first. Only if no timer id is a loft id, the timers that recorded
    # arrivals of this race are matched one-to-one to its lofts so that the number of distinct
    # (race, bird) pairs seen after release at their own loft, over all races, is maximal. A timer is mapped only
    # if it gets the same loft in EVERY optimal assignment (no guessing on ties).
    loft_of = {tid: tid for tid in timers if tid in lofts}
    free_timers = sorted(t for t, evs in timers.items() if t not in loft_of
                         and any(e["type"] == "arrival" and e.get("race_id") == race_id for e in evs))
    free_lofts = sorted(lofts - set(loft_of.values()))
    all_races = [e for e in events if e["type"] == "race"]
    if free_timers and not loft_of:
        def score(t, loft):
            if loft is None:
                return 0
            pairs = set()
            for r in all_races:
                home = {en["ring"]: en["loft_id"] for en in reversed(r["entries"])}  # first entry wins
                for e in timers[t]:
                    if e["type"] == "arrival" and owner(e, r) and home[owner(e, r)] == loft:
                        if tt[t][e["seq"]] is not None and tt[t][e["seq"]] > ts(r["release_at"]):
                            pairs.add((r["race_id"], owner(e, r)))
            return len(pairs)
        optima, best_s = [], 0
        for choice in itertools.product(free_lofts + [None], repeat=len(free_timers)):
            used = [c for c in choice if c is not None]
            if len(used) != len(set(used)):
                continue
            sc = sum(score(t, c) for t, c in zip(free_timers, choice))
            if sc > best_s:
                optima, best_s = [choice], sc
            elif sc == best_s and sc > 0:
                optima.append(choice)
        for k, t in enumerate(free_timers):
            picks = {o[k] for o in optima}
            if len(picks) == 1 and None not in picks:
                loft_of[t] = picks.pop()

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
