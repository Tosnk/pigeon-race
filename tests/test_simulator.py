"""Simulator: determinism, injected faults, and the truth property (no HTTP needed)."""
import pathlib
import sys
from decimal import Decimal

import pytest

from app import core
from simulator import sim

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "docs" / "arena"))
import oracle  # noqa: E402


def test_sim1_deterministic_for_a_seed():
    a = sim.generate_season(seed=42)
    b = sim.generate_season(seed=42)
    assert a["send_order"] == b["send_order"] and a["truth"] == b["truth"]
    assert sim.generate_season(seed=43)["send_order"] != a["send_order"]


def test_sim2_injects_the_listed_faults():
    s = sim.generate_season(seed=42)
    assert set(s["truth"]["faults"]) >= {
        "duplicates", "shuffled", "silent_timer_burst", "late_clock_check", "never_checked_power_on",
        "tampered_power_on_near_release", "late_ring_replaced", "ring_chain", "unsent_ring_replaced",
        "pre_release_entries", "entry_exactly_at_release", "unentered_birds", "neighbour_visits",
        "repeat_entries", "race_after_arrivals"}
    keys = [core.dedupe_key(e) for e in s["send_order"]]
    assert len(keys) > len(set(keys))  # duplicates really are sent


@pytest.mark.parametrize("mode", ["loft", "prefixed"])
@pytest.mark.parametrize("seed", [1, 42, 2026])
def test_sim3_truth_property_and_oracle_agreement(seed, mode):
    s = sim.generate_season(seed=seed, timer_mode=mode)
    events = s["send_order"]
    for race_id, tr in s["truth"]["races"].items():
        got = core.results_json(events, race_id)
        assert got == oracle.results(events, race_id)
        published = {r["ring"]: r["speed_m_per_min"] for r in got}
        for ring, speed in published.items():
            assert ring in tr["true_speeds"], (race_id, ring)
            assert Decimal(str(speed)) == Decimal(tr["true_speeds"][ring]), (race_id, ring)
        for ring in tr["true_speeds"]:
            if ring not in published:
                assert ring in tr["unknowable"], (race_id, ring, mode)


def test_sim4_live_races_are_deterministic_and_new():
    a = sim.generate_live_race(seed=42, index=0)
    assert a == sim.generate_live_race(seed=42, index=0)
    b = sim.generate_live_race(seed=42, index=1)
    assert a["race_id"] != b["race_id"]
    got = core.results_json(a["events"], a["race_id"])
    assert {r["ring"] for r in got} <= set(a["true_speeds"])
