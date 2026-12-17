"""Small event builders shared by the tests."""

REL = "2026-06-01T07:00:00Z"


def race(race_id="R1", release_at=REL, entries=None, distances=None):
    return {
        "type": "race",
        "race_id": race_id,
        "release_at": release_at,
        "entries": entries if entries is not None else [{"ring": "A", "loft_id": "L1"}, {"ring": "B", "loft_id": "L2"}],
        "distances_m": distances if distances is not None else {"L1": 30000, "L2": 40000},
    }


def arr(timer, seq, ring, clock, race_id="R1"):
    return {"type": "arrival", "timer_id": timer, "seq": seq, "race_id": race_id, "ring": ring, "clock": clock}


def pon(timer, seq, clock="2000-01-01T00:00:00Z"):
    return {"type": "power_on", "timer_id": timer, "seq": seq, "clock": clock}


def chk(timer, seq, clock, true_time):
    return {"type": "clock_check", "timer_id": timer, "seq": seq, "clock": clock, "true_time": true_time}


def rep(old, new):
    return {"type": "ring_replaced", "old_ring": old, "new_ring": new}


def t(hhmm, day="2026-06-01"):
    """'07:30' or '07:30:15' -> ISO UTC on the race day."""
    if hhmm.count(":") == 1:
        hhmm += ":00"
    return f"{day}T{hhmm}Z"


def c(hhmm):
    """Clock after a reset (year 2000)."""
    return t(hhmm, "2000-01-01")
