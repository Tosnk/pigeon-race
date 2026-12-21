"""Pure race logic: no I/O. Spec: docs/spec.md. Reference: docs/arena/oracle.py (must agree, ARR-7).

Events are plain dicts (the normalized payloads stored in the DB). Everything is recomputed
from the full event list on every call, so arrival order and lateness do not matter.
"""
import bisect
import itertools
from decimal import Decimal
from fractions import Fraction

from app.timeparse import parse_ts

TIMER_TYPES = ("arrival", "power_on", "clock_check")
NEAR_RELEASE_SECONDS = 30 * 60


# ---------------------------------------------------------------- identity (ING-1..3)

def dedupe_key(e: dict) -> str:
    t = e.get("type")
    if t in TIMER_TYPES:
        return f"t:{e['timer_id']}:{e['seq']}"
    if t == "race":
        return f"race:{e['race_id']}"
    if t == "ring_replaced":
        a, b = sorted((str(e["old_ring"]), str(e["new_ring"])))
        return f"ring:{a}:{b}"
    raise ValueError(f"unknown event type {t!r}")


def canonical(e: dict) -> dict:
    """Comparable form: same instant written differently, or int vs str ids, compare equal."""
    t = e["type"]
    if t == "race":
        return {"type": t, "race_id": str(e["race_id"]), "release_at": str(parse_ts(e["release_at"])),
                "entries": sorted((str(x["ring"]), str(x["loft_id"])) for x in e["entries"]),
                "distances_m": {str(k): str(Fraction(str(v))) for k, v in e["distances_m"].items()}}
    if t == "ring_replaced":
        return {"type": t, "link": dedupe_key(e)}
    out = {"type": t, "timer_id": str(e["timer_id"]), "seq": int(e["seq"]), "clock": str(parse_ts(e["clock"]))}
    if t == "arrival":
        out.update(race_id=str(e["race_id"]), ring=str(e["ring"]))
    if t == "clock_check":
        out["true_time"] = str(parse_ts(e["true_time"]))
    return out


def dedupe(events):
    seen, out = set(), []
    for e in events:
        k = dedupe_key(e)
        if k not in seen:
            seen.add(k)
            out.append(e)
    return out


# ---------------------------------------------------------------- clock (CLK-1..5)

def segments(timer_events):
    """Split one timer's events (deduped) into power_on segments with check points.

    Returns a list of dicts: {"power_on": event|None, "events": [...], "checkpoints": [(seq, offset)],
    "times": {seq: Fraction|None}}. Segment 0 has an implicit check point (-inf, 0).
    """
    evs = sorted(timer_events, key=lambda e: int(e["seq"]))
    segs = [{"power_on": None, "events": []}]
    for e in evs:
        if e["type"] == "power_on":
            segs.append({"power_on": e, "events": [e]})
        else:
            segs[-1]["events"].append(e)
    for i, sg in enumerate(segs):
        cps = [(int(e["seq"]), parse_ts(e["true_time"]) - parse_ts(e["clock"]))
               for e in sg["events"] if e["type"] == "clock_check"]
        if i == 0:
            cps = [(float("-inf"), Fraction(0))] + cps
        sg["checkpoints"] = cps
        sg["times"] = {int(e["seq"]): _true_time(e, cps) for e in sg["events"]}
    return segs


def _true_time(e, cps):
    if not cps:
        return None
    s = int(e["seq"])
    if s < cps[0][0]:
        off = cps[0][1]
    elif s >= cps[-1][0]:
        off = cps[-1][1]
    else:
        j = max(k for k, cp in enumerate(cps) if cp[0] <= s)
        off = cps[j][1] if cps[j][1] == cps[j + 1][1] else None
    return None if off is None else parse_ts(e["clock"]) + off


def true_times(timer_events):
    out = {}
    for sg in segments(timer_events):
        out.update(sg["times"])
    return out


# ---------------------------------------------------------------- rings (RNG-1..3)

class _Rings:
    def __init__(self, events):
        self.parent = {}
        for e in events:
            if e["type"] == "ring_replaced":
                a, b = self.find(str(e["old_ring"])), self.find(str(e["new_ring"]))
                if a != b:
                    self.parent[a] = b

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x


# ---------------------------------------------------------------- timer -> loft (MAP-1..3)

def _max_assignment(w):
    """Hungarian algorithm on a square matrix of weights (maximize). Returns (total, col_of_row)."""
    n = len(w)
    INF = float("inf")
    cost = [[-x for x in row] for row in w]
    u, v, p, way = [0] * (n + 1), [0] * (n + 1), [0] * (n + 1), [0] * (n + 1)
    for i in range(1, n + 1):
        p[0], j0 = i, 0
        minv, used = [INF] * (n + 1), [False] * (n + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], INF, 0
            for j in range(1, n + 1):
                if not used[j]:
                    cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j], way[j] = cur, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(n + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
    col = [0] * n
    for j in range(1, n + 1):
        if p[j]:
            col[p[j] - 1] = j - 1
    return sum(w[i][col[i]] for i in range(n)), col


def infer_lofts(free_timers, free_lofts, weight):
    """MAP-2: map a timer only if its loft is the same in every maximum assignment and weight > 0."""
    if not free_timers or not free_lofts:
        return {}
    n = max(len(free_timers), len(free_lofts))
    w = [[0] * n for _ in range(n)]
    for i, t in enumerate(free_timers):
        for j, lo in enumerate(free_lofts):
            w[i][j] = weight(t, lo)
    best, col = _max_assignment(w)
    out = {}
    if best <= 0:
        return out
    forbid = -(10 ** 9)
    for i, t in enumerate(free_timers):
        j = col[i]
        if j >= len(free_lofts) or w[i][j] <= 0:
            continue
        saved, w[i][j] = w[i][j], forbid
        alt, _ = _max_assignment(w)
        w[i][j] = saved
        if alt < best:
            out[t] = free_lofts[j]
    return out


# ---------------------------------------------------------------- results (ARR-1..7)

def _entry_owner(race, rings):
    """({entered ring: loft}, function arrival -> entered ring or None) for one race (RNG-1..3, ARR-3)."""
    entries, by_component = {}, {}
    for en in race["entries"]:
        entries.setdefault(str(en["ring"]), str(en["loft_id"]))
    for ring in entries:
        by_component.setdefault(rings.find(ring), []).append(ring)
    race_id = str(race["race_id"])

    def owner(e):
        if str(e["race_id"]) != race_id:
            return None
        ring = str(e["ring"])
        if ring in entries:
            return ring
        same_bird = by_component.get(rings.find(ring), [])
        return same_bird[0] if len(same_bird) == 1 else None
    return entries, owner


def _homes_seen(events, rings, timers, tt):
    """MAP-2 evidence: {(timer, loft): {(race, bird)}} for birds of that loft seen after release, all races."""
    races = {str(r["race_id"]): (parse_ts(r["release_at"]), *_entry_owner(r, rings))
             for r in events if r["type"] == "race"}
    seen = {}
    for t, evs in timers.items():
        for e in evs:
            if e["type"] != "arrival" or str(e["race_id"]) not in races:
                continue
            release, entries, owner = races[str(e["race_id"])]
            when, bird = tt[t][int(e["seq"])], owner(e)
            if bird and when is not None and when > release:
                seen.setdefault((t, entries[bird]), set()).add((str(e["race_id"]), bird))
    return seen


def compute_results(events, race_id):
    """None for an unknown race; else [(entry_ring, Decimal speed)] sorted per ARR-5."""
    race_id = str(race_id)
    events = dedupe(events)
    race = next((e for e in events if e["type"] == "race" and str(e["race_id"]) == race_id), None)
    if race is None:
        return None
    release = parse_ts(race["release_at"])
    distances = {str(k): Fraction(str(v)) for k, v in race["distances_m"].items()}
    rings = _Rings(events)
    entries, owner = _entry_owner(race, rings)

    timers = {}
    for e in events:
        if e["type"] in TIMER_TYPES:
            timers.setdefault(str(e["timer_id"]), []).append(e)
    tt = {tid: true_times(evs) for tid, evs in timers.items()}

    loft_of = {tid: tid for tid in timers if tid in distances}
    if not loft_of:  # MAP-4: infer only when timer ids and loft ids are clearly different sets
        free = sorted(t for t, evs in timers.items() if any(
            e["type"] == "arrival" and str(e["race_id"]) == race_id for e in evs))
        homes = _homes_seen(events, rings, {t: timers[t] for t in free}, tt)
        loft_of = infer_lofts(free, sorted(distances), lambda t, lo: len(homes.get((t, lo), ())))

    by_loft = {}
    for tid, lo in loft_of.items():
        by_loft.setdefault(lo, []).append(tid)

    out = []
    for ring, loft in entries.items():
        if loft not in distances:
            continue
        flight = None
        for tid in sorted(by_loft.get(loft, [])):
            own = sorted(timers[tid], key=lambda e: int(e["seq"]))
            times = tt[tid]
            for i, e in enumerate(own):
                if e["type"] != "arrival" or owner(e) != ring:
                    continue
                v = times[int(e["seq"])]
                if v is None:
                    later = (times[int(x["seq"])] for x in own[i + 1:])
                    if any(x is not None and x <= release for x in later):
                        continue  # ARR-2: proven to be before release
                    break
                if v <= release:
                    continue
                flight = v - release
                break
            if flight is not None:
                break
        if flight is None:
            continue
        exact = distances[loft] * 60 / flight
        out.append((exact, ring))
    out.sort(key=lambda x: (-x[0], x[1]))
    return [(ring, _round2(s)) for s, ring in out]


def _round2(f: Fraction) -> Decimal:
    """Exact half-up to two decimals (speeds are never negative), with no precision limit."""
    cents = (f * 200 + 1) // 2
    return Decimal(f"{cents // 100}.{cents % 100:02d}")


def results_json(events, race_id):
    """Same shape as oracle.results: list of {"ring", "speed_m_per_min": float} or None."""
    r = compute_results(events, race_id)
    return None if r is None else [{"ring": ring, "speed_m_per_min": float(s)} for ring, s in r]


# ---------------------------------------------------------------- clock audit (AUD-1..2)

def clock_audit(events, timer_id, conflicts=()):
    timer_id = str(timer_id)
    events = dedupe(events)
    mine = [e for e in events if e["type"] in TIMER_TYPES and str(e["timer_id"]) == timer_id]
    if not mine:
        return None
    releases = sorted((parse_ts(e["release_at"]), str(e["race_id"])) for e in events if e["type"] == "race")
    segs_out, flags = [], []
    for i, sg in enumerate(segments(mine)):
        cps = sg["checkpoints"]
        explicit = [(s, o) for s, o in cps if s != float("-inf")]
        offsets_differ = any(cps[k][1] != cps[k + 1][1] for k in range(len(cps) - 1))
        if i == 0:
            status = "inconsistent" if offsets_differ else "initial"
        elif not explicit:
            status = "unchecked"
        else:
            status = "inconsistent" if offsets_differ else "checked"
        arrivals = [e for e in sg["events"] if e["type"] == "arrival"]
        unknown = sum(1 for e in arrivals if sg["times"][int(e["seq"])] is None)
        po = sg["power_on"]
        segs_out.append({
            "index": i,
            "power_on_seq": int(po["seq"]) if po else None,
            "power_on_clock": po["clock"] if po else None,
            "checks": [{"seq": s, "offset_seconds": float(o)} for s, o in explicit],
            "status": status,
            "implicit_reset": offsets_differ,
            "arrivals": len(arrivals),
            "arrivals_unknown_time": unknown,
        })
        if status == "unchecked" and arrivals:
            flags.append({"code": "unchecked_segment_with_arrivals",
                          "detail": f"segment {i} (power_on seq {po['seq']}): {len(arrivals)} arrivals, no clock_check"})
        if i == 0 and any(o != 0 for _, o in explicit):
            s, o = next((s, o) for s, o in explicit if o != 0)
            flags.append({"code": "nonzero_check_without_power_on",
                          "detail": f"clock_check seq {s} shows offset {float(o):+.0f} s before any power_on"})
        if len({o for _, o in explicit}) > 1:
            flags.append({"code": "checks_disagree",
                          "detail": f"segment {i}: checks give offsets " + ", ".join(f"{float(o):+.0f} s" for _, o in explicit)})
        if po is not None and explicit:
            pt = sg["times"][int(po["seq"])]
            start = len(releases) if pt is None else bisect.bisect_left(releases, (pt - NEAR_RELEASE_SECONDS, ""))
            for rel, rid in itertools.takewhile(lambda x: x[0] < pt + NEAR_RELEASE_SECONDS, itertools.islice(releases, start, None)):
                if abs(pt - rel) < NEAR_RELEASE_SECONDS:
                    flags.append({"code": "power_on_near_release",
                                  "detail": f"power_on seq {po['seq']} is {float(pt - rel) / 60:+.1f} min from release of {rid}"})
    for cf in conflicts:
        if cf["dedupe_key"].startswith(f"t:{timer_id}:"):
            flags.append({"code": "conflicting_duplicate",
                          "detail": f"{cf['dedupe_key']} was re-sent with different content; the first copy is kept"})
    return {"timer_id": timer_id, "segments": segs_out, "flags": flags}


def audit_summary(events, conflicts=()):
    ids = sorted({str(e["timer_id"]) for e in events if e["type"] in TIMER_TYPES})
    out = []
    for tid in ids:
        a = clock_audit(events, tid, conflicts)
        out.append({"timer_id": tid, "segments": len(a["segments"]),
                    "arrivals_unknown_time": sum(s["arrivals_unknown_time"] for s in a["segments"]),
                    "flags": sorted({f["code"] for f in a["flags"]})})
    out.sort(key=lambda x: (not x["flags"], x["timer_id"]))
    return out
