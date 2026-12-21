"""Timer simulator (spec SIM-1..4).

Generates a deterministic season with injected faults, sends it to the app over HTTP, writes what
it sent and its ground truth to /shared, then keeps adding one new race every LIVE_INTERVAL seconds.

The simulator does NOT implement the result rules. Its truth is physical: when each bird really
entered which loft. It only marks birds whose time it deliberately made unknowable (an unchecked
clock segment, a ring replacement that is never sent). scripts/check.py compares the app with the
oracle and with this truth.
"""
import itertools
import json
import os
import pathlib
import random
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

# Every id starts with "SIM-", so a scenario posted by someone else never shares a key with ours (SIM-5).
LOFTS = ["SIM-L1", "SIM-L2", "SIM-L3", "SIM-L4"]
BIRDS = {f"SIM-26-{i:04d}": LOFTS[(i - 1) // 3] for i in range(1, 13)}  # 3 birds per loft
EPOCH_2000 = datetime(2000, 1, 1, tzinfo=timezone.utc)
SEASON_DAYS = [datetime(2026, 5, 2, 7, tzinfo=timezone.utc), datetime(2026, 5, 9, 7, tzinfo=timezone.utc),
               datetime(2026, 5, 16, 7, tzinfo=timezone.utc)]


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tid(loft, mode):
    return loft if mode == "loft" else loft.replace("SIM-L", "SIM-T")


def speed_str(distance, flight_seconds):
    s = Decimal(str(distance)) * 60 / Decimal(flight_seconds)
    return str(s.quantize(Decimal("0.01"), ROUND_HALF_UP))


class Timeline:
    """Physical events per loft in true time, plus each timer's clock state."""

    def __init__(self):
        self.items = []  # (true_dt, order, loft, kind, data)
        self.n = 0

    def add(self, when, loft, kind, **data):
        self.n += 1
        self.items.append((when, self.n, loft, kind, data))

    def timer_events(self, mode, seq_base=0, clock_resets=None):
        """Turn physical items into timer events with seq and timer clocks.

        clock_resets: {loft: [power_on true datetimes]} decides what the clock shows.
        """
        out = {}
        per_loft = {}
        for it in sorted(self.items, key=lambda x: (x[0], x[1])):
            per_loft.setdefault(it[2], []).append(it)
        for loft, items in per_loft.items():
            seq = seq_base
            last_reset = None
            for when, order, _, kind, data in items:
                seq += 1
                if kind == "power_on":
                    last_reset = when
                clock = when if last_reset is None else EPOCH_2000 + (when - last_reset)
                ev = {"type": kind, "timer_id": tid(loft, mode), "seq": seq, "clock": iso(clock)}
                if kind == "arrival":
                    ev.update(race_id=data["race_id"], ring=data["ring"])
                if kind == "clock_check":
                    ev["true_time"] = iso(when)
                out[order] = (when, ev, data)
        return out


def generate_season(seed=2026, timer_mode="loft"):
    rng = random.Random(seed)
    tl = Timeline()
    races, truth_races, faults = [], {}, set()
    special = {}  # order -> tag for delivery faults
    worn = {r: r for r in BIRDS}  # physical ring each bird wears now

    for ri, release in enumerate(SEASON_DAYS):
        race_id = f"SIM-2026-R{ri + 1:02d}"
        distances = {lo: rng.randint(40_000, 120_000) for lo in LOFTS}
        if ri == 1:
            distances["SIM-L3"] = rng.randint(40_000, 120_000) + 0.5  # non-integer distance (exact in binary)
        omitted = {0: "SIM-26-0012", 1: "SIM-26-0006", 2: "SIM-26-0003"}[ri]
        # ring changes happen between races: entries use the ring at entry time
        if ri == 1:
            worn["SIM-26-0005"] = "SIM-26-0105"  # replaced after entry, notice sent late
        entry_ring = {b: (b if ri < 2 else {"SIM-26-0005": "SIM-26-0105"}.get(b, b)) for b in BIRDS}
        if ri == 2:
            worn["SIM-26-0005"] = "SIM-26-0205"  # chain 0005 -> 0105 -> 0205
            worn["SIM-26-0009"] = "SIM-26-0309"  # notice never sent
        entries = [{"ring": entry_ring[b], "loft_id": lo} for b, lo in BIRDS.items() if b != omitted]
        races.append({"type": "race", "race_id": race_id, "release_at": iso(release),
                      "entries": entries, "distances_m": dict(distances)})
        tr = {"true_speeds": {}, "unknowable": []}
        truth_races[race_id] = tr

        lost = "SIM-26-0001" if ri == 1 else None
        neighbour_bird = rng.choice([b for b in BIRDS if b not in (lost, omitted)])
        for b, home in BIRDS.items():
            ring = worn[b]
            if b == lost:
                faults.add("lost_bird")
                continue
            speed = rng.uniform(900, 1500)
            flight = int(float(distances[home]) / speed * 60)
            home_at = release + timedelta(seconds=flight)
            if b == omitted:
                tl.add(home_at, home, "arrival", race_id=race_id, ring=ring)
                faults.add("unentered_birds")
                continue
            if b == neighbour_bird:
                nb = LOFTS[(LOFTS.index(home) + 1) % 4]
                tl.add(home_at - timedelta(minutes=rng.randint(3, 9)), nb, "arrival", race_id=race_id, ring=ring)
                faults.add("neighbour_visits")
            if ri == 0 and b == "SIM-26-0004":
                tl.add(release, home, "arrival", race_id=race_id, ring=ring)
                faults.add("entry_exactly_at_release")
            if ri == 1 and b == "SIM-26-0010":
                tl.add(release - timedelta(minutes=40), home, "arrival", race_id=race_id, ring=ring)
                faults.add("pre_release_entries")
            tl.add(home_at, home, "arrival", race_id=race_id, ring=ring)
            if rng.random() < 0.3:
                tl.add(home_at + timedelta(minutes=rng.randint(2, 30)), home, "arrival", race_id=race_id, ring=ring)
                faults.add("repeat_entries")
            tr["true_speeds"][entry_ring[b]] = speed_str(distances[home], flight)

        if ri == 0:  # L2 loses power mid-race; the judge's check is delivered last
            tl.add(release + timedelta(minutes=50), "SIM-L2", "power_on")
            tl.add(release + timedelta(hours=3), "SIM-L2", "clock_check", tag="late_check")
            faults.add("late_clock_check")
        if ri == 1:  # L3 resets its clock 10 minutes before release: the audit must flag it
            tl.add(release - timedelta(minutes=10), "SIM-L3", "power_on")
            tl.add(release + timedelta(hours=4), "SIM-L3", "clock_check")
            faults.add("tampered_power_on_near_release")
        if ri == 2:  # L4 loses power after release and is never checked
            tl.add(release + timedelta(minutes=5), "SIM-L4", "power_on")
            faults.add("never_checked_power_on")
            tr["unknowable"] += [entry_ring[b] for b, lo in BIRDS.items() if lo == "SIM-L4" and b != omitted]
            tr["unknowable"].append(entry_ring["SIM-26-0009"])
            faults.update({"ring_chain", "unsent_ring_replaced"})

    timer = tl.timer_events(timer_mode)
    # ---- delivery: base order by true time (race events 2 h before release), then faults
    rings = [(SEASON_DAYS[1] - timedelta(hours=1), {"type": "ring_replaced", "old_ring": "SIM-26-0005",
                                                     "new_ring": "SIM-26-0105"}, "late_ring"),
             (SEASON_DAYS[2] - timedelta(hours=3), {"type": "ring_replaced", "old_ring": "SIM-26-0105",
                                                     "new_ring": "SIM-26-0205"}, None)]
    base = [(SEASON_DAYS[i] - timedelta(hours=2), r, "race3" if i == 2 else None) for i, r in enumerate(races)]
    base += [(when, ev, data.get("tag")) for when, ev, data in timer.values()]
    base += rings
    base.sort(key=lambda x: x[0])

    late, silent, normal = [], [], []
    burst_timer = tid("SIM-L1", timer_mode)
    r1_end = SEASON_DAYS[0] + timedelta(hours=12)
    for when, ev, tag in base:
        if tag in ("late_check", "late_ring"):
            late.append(ev)
        elif ev.get("timer_id") == burst_timer and when < r1_end:
            silent.append(ev)
        else:
            normal.append(ev)
    faults.update({"silent_timer_burst", "late_ring_replaced"})

    # race 3 announced after some of its arrivals
    r3 = next(e for e in normal if e.get("type") == "race" and e["race_id"] == "SIM-2026-R03")
    normal.remove(r3)
    first_r3 = next(i for i, e in enumerate(normal) if e.get("race_id") == "SIM-2026-R03" and e["type"] == "arrival")
    normal.insert(first_r3 + 3, r3)
    faults.add("race_after_arrivals")

    # shuffle inside windows of 12 events
    shuffled = []
    for i in range(0, len(normal), 12):
        w = normal[i:i + 12]
        rng.shuffle(w)
        shuffled += w
    faults.add("shuffled")
    send = shuffled + silent + late

    # retries: ~15% of events are sent again later
    for ev in rng.sample(send, k=len(send) * 15 // 100):
        pos = rng.randint(send.index(ev) + 1, len(send))
        send.insert(pos, dict(ev))
    faults.add("duplicates")

    # one conflicting re-send of an irrelevant repeat entry on L2, appended last
    l2 = [e for e in send if e.get("timer_id") == tid("SIM-L2", timer_mode) and e["type"] == "arrival"]
    victim = l2[-1]
    send.append(dict(victim, ring="SIM-26-9999"))
    faults.add("conflicting_duplicate")

    flags = {tid("SIM-L2", timer_mode): ["conflicting_duplicate"],
             tid("SIM-L3", timer_mode): ["power_on_near_release"],
             tid("SIM-L4", timer_mode): ["unchecked_segment_with_arrivals"]}
    return {"send_order": send, "truth": {"seed": seed, "timer_mode": timer_mode, "faults": sorted(faults),
                                          "races": truth_races, "expected_flags": flags}}


def live_race_id(index):
    return f"SIM-2026-L{index + 1:03d}"


def first_live_index(race_ids):
    """Where to continue after a restart: the last live race the app has. It may be half-sent, so send it again."""
    known = [int(r.rsplit("L", 1)[1]) for r in race_ids if r.startswith("SIM-2026-L")]
    return max(known) - 1 if known else 0


def generate_live_race(seed=2026, index=0, timer_mode="loft"):
    """One more race after the season. Each race day starts with a reset and a judge's check."""
    rng = random.Random(f"{seed}-live-{index}")
    release = datetime(2026, 5, 23, 7, tzinfo=timezone.utc) + timedelta(days=7 * index)
    race_id = live_race_id(index)
    current = {b: b for b in BIRDS}
    current.update({"SIM-26-0005": "SIM-26-0205", "SIM-26-0009": "SIM-26-0309"})
    tl = Timeline()
    distances = {lo: rng.randint(40_000, 120_000) for lo in LOFTS}
    entered = [b for b in BIRDS if int(b[-2:]) % 3 != 0]  # 2 birds per loft
    truth = {}
    for lo in LOFTS:
        tl.add(release - timedelta(hours=2), lo, "power_on")
        tl.add(release - timedelta(hours=1), lo, "clock_check")
    for b in entered:
        home = BIRDS[b]
        flight = int(distances[home] / rng.uniform(900, 1500) * 60)
        tl.add(release + timedelta(seconds=flight), home, "arrival", race_id=race_id, ring=current[b])
        truth[current[b]] = speed_str(distances[home], flight)
    events = [{"type": "race", "race_id": race_id, "release_at": iso(release),
               "entries": [{"ring": current[b], "loft_id": BIRDS[b]} for b in entered], "distances_m": distances}]
    events += [ev for _, ev, _ in sorted(tl.timer_events(timer_mode, seq_base=10_000 * (index + 1)).values(),
                                         key=lambda x: x[0])]
    events.append(dict(events[-1]))  # a retry
    return {"race_id": race_id, "events": events, "true_speeds": truth, "unknowable": []}


# ------------------------------------------------------------------ sending

def post(url, ev, attempts=30):
    data = json.dumps(ev).encode()
    for i in range(attempts):
        try:
            req = urllib.request.Request(url + "/events", data, {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                if 200 <= r.status < 300:
                    return
        except urllib.error.HTTPError as e:
            if e.code < 500:
                print(f"rejected {e.code}: {ev}", flush=True)
                return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(min(2 ** i * 0.2, 5))
    raise SystemExit(f"app unreachable, gave up on {ev}")


def write_json(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1))
    tmp.replace(path)


def main():
    url = os.environ.get("APP_URL", "http://app:8000")
    seed = int(os.environ.get("SEED", "2026"))
    mode = os.environ.get("TIMER_MODE", "loft")
    delay = float(os.environ.get("SEND_DELAY", "0.02"))
    interval = float(os.environ.get("LIVE_INTERVAL", "60"))
    shared = pathlib.Path(os.environ.get("SHARED_DIR", "/shared"))
    shared.mkdir(parents=True, exist_ok=True)

    season = generate_season(seed, mode)
    truth = dict(season["truth"], season_complete=False, complete_races=[])
    write_json(shared / "truth.json", truth)
    sent = []
    print(f"sending season: {len(season['send_order'])} events (seed {seed}, timers {mode})", flush=True)
    for ev in season["send_order"]:
        post(url, ev)
        sent.append(ev)
        time.sleep(delay)
    write_json(shared / "sent.json", sent)
    truth.update(season_complete=True, complete_races=sorted(truth["races"]))
    write_json(shared / "truth.json", truth)
    print("season sent; live races every", interval, "s", flush=True)

    with urllib.request.urlopen(url + "/races", timeout=30) as r:
        resume = first_live_index([x["race_id"] for x in json.loads(r.read())])
    for i in itertools.count():
        lr = generate_live_race(seed, i, mode)
        sent += lr["events"]
        if i < resume:  # already in the app from an earlier run
            truth["races"][lr["race_id"]] = {"true_speeds": lr["true_speeds"], "unknowable": lr["unknowable"]}
            truth["complete_races"].append(lr["race_id"])
            continue
        time.sleep(interval)
        for ev in lr["events"]:
            post(url, ev)
            time.sleep(delay)
        write_json(shared / "sent.json", sent)
        truth["races"][lr["race_id"]] = {"true_speeds": lr["true_speeds"], "unknowable": lr["unknowable"]}
        truth["complete_races"].append(lr["race_id"])
        write_json(shared / "truth.json", truth)
        print("live race sent:", lr["race_id"], flush=True)


if __name__ == "__main__":
    sys.exit(main())
