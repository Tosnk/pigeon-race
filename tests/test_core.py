"""Core rules (pure functions, no DB). Test names start with the spec requirement ID."""
import json
import pathlib
import random
import sys
from decimal import Decimal
from fractions import Fraction

import pytest

from app import core
from app.timeparse import parse_ts
from tests.helpers import arr, c, chk, pon, race, rep, t

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIXTURES = sorted((ROOT / "docs" / "arena" / "scenarios").glob("*.json"))
sys.path.insert(0, str(ROOT / "docs" / "arena"))
import oracle  # noqa: E402


def res(events, race_id="R1"):
    out = core.compute_results(events, race_id)
    return None if out is None else [(r, str(s)) for r, s in out]


# ---- ARR-7: every fixture, against the stored expectation and the oracle ----

@pytest.mark.parametrize("path", FIXTURES, ids=[p.stem for p in FIXTURES])
def test_arr7_fixture_matches_expected_and_oracle(path):
    sc = json.loads(path.read_text())
    got = core.results_json(sc["events"], sc["race_id"])
    assert got == sc["expected"]
    assert got == oracle.results(sc["events"], sc["race_id"])


def test_arr7_fixture_count():
    assert len(FIXTURES) == 46


# ---- ING-5: exact time parsing ----

def test_ing5_parse_ts_exact_fraction_and_offsets():
    assert parse_ts("2026-06-01T07:00:00Z") == parse_ts("2026-06-01T09:00:00+02:00")
    assert parse_ts("2026-06-01T07:00:00.1234567Z") - parse_ts("2026-06-01T07:00:00Z") == Fraction(1234567, 10_000_000)
    with pytest.raises(ValueError):
        parse_ts("2026-06-01 07:00")
    with pytest.raises(ValueError):
        parse_ts("2026-13-01T07:00:00Z")


def test_ing5_decimal_distance_is_not_float():
    # 1.1 as float is not exactly 1.1; as Decimal string it is.
    ev = [race(entries=[{"ring": "A", "loft_id": "L1"}], distances={"L1": Decimal("1000.1")}), arr("L1", 1, "A", t("07:01"))]
    assert res(ev) == [("A", "1000.10")]


# ---- CLK ----

def test_clk1_segment0_uses_raw_clock():
    assert res([race(), arr("L1", 1, "A", t("07:30"))]) == [("A", "1000.00")]


def test_clk2_check_corrects_whole_segment_before_and_after():
    ev = [race(), pon("L1", 1), arr("L1", 2, "A", c("00:30")), chk("L1", 3, c("01:00"), t("07:20"))]
    # offset 07:20 - 01:00 = 06:20 -> A at 06:50 is before release -> skipped; no other arrival
    assert res(ev) == []
    ev = [race(), pon("L1", 1), chk("L1", 2, c("00:10"), t("06:40")), arr("L1", 3, "A", c("01:00"))]
    assert res(ev) == [("A", "1000.00")]  # 01:00 + 06:30 = 07:30


def test_clk3_unchecked_reset_segment_is_unknown_until_check_arrives():
    ev = [race(), pon("L1", 1), arr("L1", 2, "A", c("00:40"))]
    assert res(ev) == []
    ev.append(chk("L1", 3, c("01:00"), t("07:50")))  # offset 06:50 -> A at 07:30
    assert res(ev) == [("A", "1000.00")]


def test_clk3_check_does_not_cross_a_later_power_on():
    ev = [race(), pon("L1", 1), chk("L1", 2, c("00:10"), t("06:40")), pon("L1", 3), arr("L1", 4, "A", c("00:30"))]
    assert res(ev) == []


def test_clk4_disagreeing_checks_make_middle_unknown():
    ev = [race(), pon("L1", 1), chk("L1", 2, c("00:10"), t("07:10")), arr("L1", 3, "A", c("00:25")),
          chk("L1", 4, c("00:40"), t("07:50"))]
    assert res(ev) == []
    ev2 = [race(), pon("L1", 1), chk("L1", 2, c("00:10"), t("07:10")), arr("L1", 3, "A", c("00:25")),
           chk("L1", 4, c("00:40"), t("07:40"))]  # same offset -> known: 07:25
    assert res(ev2) == [("A", "1200.00")]


def test_clk5_nonzero_check_in_segment0_then_late_power_on():
    ev = [race(), arr("L1", 3, "A", t("07:20")), chk("L1", 5, t("07:25"), t("07:35")), arr("L1", 8, "A", t("07:30"))]
    assert res(ev) == []  # seq 3 unknown and first
    ev.append(pon("L1", 2, t("06:00")))
    assert res(ev) == [("A", "1000.00")]  # seq 3 -> 07:30


def test_clk5_after_nonzero_check_uses_its_offset():
    ev = [race(), chk("L1", 5, t("07:25"), t("07:35")), arr("L1", 8, "A", t("07:30"))]
    assert res(ev) == [("A", "750.00")]  # 07:40 -> 40 min


# ---- MAP ----

def test_map1_identity_mapping():
    assert res([race(), arr("L1", 1, "A", t("07:30")), arr("L2", 1, "B", t("07:40"))]) == [("A", "1000.00"), ("B", "1000.00")]


def test_map2_inferred_mapping_when_ids_differ():
    ev = [race(), arr("T-1", 1, "A", t("07:30")), arr("T-1", 2, "B", t("07:35")), arr("T-2", 1, "B", t("07:50"))]
    assert res(ev) == [("A", "1000.00"), ("B", "800.00")]


def test_map2_tie_is_not_guessed():
    ev = [race(), arr("T-x", 1, "A", t("07:30")), arr("T-x", 2, "B", t("07:40"))]
    assert res(ev) == []


def test_map2_large_inference_is_fast():
    n = 30
    entries = [{"ring": f"R{i:02d}", "loft_id": f"L{i:02d}"} for i in range(n)]
    dist = {f"L{i:02d}": 30000 for i in range(n)}
    ev = [race(entries=entries, distances=dist)] + [arr(f"T{i:02d}", 1, f"R{i:02d}", t("07:30")) for i in range(n)]
    out = res(ev)
    assert len(out) == n and all(s == "1000.00" for _, s in out)


def test_map2_evidence_from_other_races_breaks_a_tie():
    r2 = race("R2", release_at="2026-06-08T07:00:00Z")
    day2 = lambda hm: t(hm, "2026-06-08")  # noqa: E731
    # R2 alone is a tie: T-1 and T-2 both saw only A. R1 shows which timer stands where.
    r1 = [race(), arr("T-1", 1, "A", t("07:30")), arr("T-2", 1, "B", t("07:40"))]
    ev = [r2, arr("T-2", 5, "A", day2("07:20"), "R2"), arr("T-1", 5, "A", day2("07:30"), "R2")]
    assert res(ev, "R2") == []
    assert res(r1 + ev, "R2") == [("A", "1000.00")]


def test_map4_foreign_timer_is_never_home_when_ids_match():
    # B is lost; a timer outside this race saw it. Timer L2 has not sent anything yet.
    ev = [race(), arr("L1", 1, "A", t("07:30")), arr("L9", 1, "B", t("07:20"))]
    assert res(ev) == [("A", "1000.00")]


def test_map3_neighbour_visit_not_counted():
    ev = [race(), arr("L1", 1, "B", t("07:20")), arr("L2", 1, "B", t("07:50"))]
    assert res(ev) == [("B", "800.00")]


# ---- RNG ----

def test_rng1_chain_in_any_order_and_late():
    ev = [race(), arr("L1", 1, "A3", t("07:30"))]
    assert res(ev) == []
    ev += [rep("A2", "A3"), rep("A", "A2")]
    assert res(ev) == [("A", "1000.00")]


def test_rng1_reverse_direction_link():
    # entries already use the new ring, the timer saw the old one
    ev = [race(), rep("A0", "A"), arr("L1", 1, "A0", t("07:30"))]
    assert res(ev) == [("A", "1000.00")]


def test_rng2_component_with_two_entries_is_ambiguous():
    ev = [race(entries=[{"ring": "A", "loft_id": "L1"}, {"ring": "B", "loft_id": "L1"}]), rep("A", "X"), rep("B", "X"),
          arr("L1", 1, "X", t("07:30"))]
    assert res(ev) == []


def test_rng2_ring_literally_in_entries_wins():
    ev = [race(), rep("A", "B"), arr("L1", 1, "A", t("07:30")), arr("L2", 1, "B", t("07:40"))]
    assert res(ev) == [("A", "1000.00"), ("B", "1000.00")]


def test_rng3_unknown_ring_ignored():
    assert res([race(), arr("L1", 1, "ZZZ", t("07:30"))]) == []


# ---- ARR ----

def test_arr1_strictly_after_release_and_first_only():
    ev = [race(), arr("L1", 1, "A", t("06:50")), arr("L1", 2, "A", t("07:00")), arr("L1", 3, "A", t("07:30")),
          arr("L1", 4, "A", t("07:20"))]
    # seq order: 06:50 skip, 07:00 == release skip, 07:30 first after release (seq 4 is later by seq)
    assert res(ev) == [("A", "1000.00")]


def test_arr2_unknown_first_blocks_bird():
    ev = [race(), pon("L1", 1), arr("L1", 2, "A", c("00:10")), pon("L1", 3), chk("L1", 4, c("00:05"), t("07:25")),
          arr("L1", 5, "A", c("00:10"))]
    # segment 2 starts at seq 3 with clock 00:00 -> true 07:20 > release: no proof that seq 2 was early
    assert res(ev) == []


def test_arr2_later_known_event_proves_unknown_was_pre_release():
    ev = [race(), pon("L1", 1), arr("L1", 2, "A", c("00:10")), pon("L1", 3), chk("L1", 4, c("00:05"), t("06:55")),
          arr("L1", 5, "A", c("00:40"))]
    # power_on seq 3 is at 06:50 (<= release), so seq 2 was before release; seq 5 = 07:30
    assert res(ev) == [("A", "1000.00")]


def test_arr3_other_race_id_unentered_and_missing_distance():
    ev = [race(entries=[{"ring": "A", "loft_id": "L1"}, {"ring": "B", "loft_id": "L9"}]),
          arr("L1", 1, "A", t("07:20"), race_id="R0"), arr("L1", 2, "A", t("07:30")), arr("L1", 3, "Q", t("07:10")),
          arr("L9", 1, "B", t("07:10"))]
    assert res(ev) == [("A", "1000.00")]


def test_arr3_unknown_race_is_none():
    assert core.compute_results([race()], "NOPE") is None


def test_arr4_half_up_rounding_and_exact_division():
    # 2000.005 m in 1 min is an exact half; 10001 m in 7 min = 1428.7142857...
    ev = [race(entries=[{"ring": "A", "loft_id": "L1"}], distances={"L1": Decimal("2000.005")}), arr("L1", 1, "A", t("07:01"))]
    assert res(ev) == [("A", "2000.01")]  # banker's rounding would give 2000.00
    ev = [race(entries=[{"ring": "A", "loft_id": "L1"}], distances={"L1": 10001}), arr("L1", 1, "A", t("07:07"))]
    assert res(ev) == [("A", "1428.71")]


def test_arr4_huge_values_do_not_break_rounding():
    ev = [race(entries=[{"ring": "A", "loft_id": "L1"}], distances={"L1": 10 ** 30}), arr("L1", 1, "A", t("08:00"))]
    assert [r for r, _ in res(ev)] == ["A"]


def test_arr5_sort_by_exact_speed_then_ring():
    # Z: 1000.004..., A: 1000.001... -> both show 1000.00, Z first by exact speed
    ev = [race(entries=[{"ring": "Z", "loft_id": "L1"}, {"ring": "A", "loft_id": "L2"}, {"ring": "M", "loft_id": "L3"}],
               distances={"L1": Decimal("60000.24"), "L2": Decimal("60000.06"), "L3": Decimal("60000.06")}),
          arr("L1", 1, "Z", t("08:00")), arr("L2", 1, "A", t("08:00")), arr("L3", 1, "M", t("08:00"))]
    assert res(ev) == [("Z", "1000.00"), ("A", "1000.00"), ("M", "1000.00")]


@pytest.mark.parametrize("path", FIXTURES[::5], ids=[p.stem for p in FIXTURES[::5]])
def test_arr6_order_and_exact_duplicates_do_not_matter(path):
    sc = json.loads(path.read_text())
    base = core.results_json(sc["events"], sc["race_id"])
    # only safe when the fixture has no conflicting copies of one key
    keys = {}
    for e in sc["events"]:
        keys.setdefault(core.dedupe_key(e), set()).add(json.dumps(core.canonical(e), sort_keys=True))
    if any(len(v) > 1 for v in keys.values()):
        pytest.skip("fixture has conflicting copies: first-wins depends on order by design (ING-2)")
    rnd = random.Random(7)
    for _ in range(20):
        ev = list(sc["events"]) + rnd.sample(sc["events"], k=min(5, len(sc["events"])))
        rnd.shuffle(ev)
        assert core.results_json(ev, sc["race_id"]) == base


# ---- ING-1..3 at the core level ----

def test_ing1_dedupe_keys():
    assert core.dedupe_key(arr("L1", 7, "A", t("07:00"))) == "t:L1:7"
    assert core.dedupe_key(race()) == "race:R1"
    assert core.dedupe_key(rep("B", "A")) == "ring:A:B"


def test_ing2_first_copy_wins_on_conflict():
    ev = [race(), arr("L1", 1, "A", t("07:30")), arr("L1", 1, "A", t("07:15"))]
    assert res(ev) == [("A", "1000.00")]


def test_ing3_ring_replaced_swapped_is_same_key():
    assert core.dedupe_key(rep("A", "B")) == core.dedupe_key(rep("B", "A"))


def test_ing4_arrival_before_race_counts_once_race_arrives():
    ev = [arr("L1", 1, "A", t("07:30"))]
    assert core.compute_results(ev, "R1") is None
    assert res(ev + [race()]) == [("A", "1000.00")]


def test_ing5_lenient_iso_forms():
    want = parse_ts("2026-06-01T07:30:00Z")
    for v in ("2026-06-01T07:30Z", "2026-06-01T09:30:00+0200", "2026-06-01T07:30:00", "2026-06-01 07:30:00Z"):
        assert parse_ts(v) == want, v
