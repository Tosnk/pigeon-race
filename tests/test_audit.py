"""Clock audit (the one dispute we close)."""
from app import core
from app.timeparse import parse_ts
from tests.helpers import arr, c, chk, pon, race, t


def codes(a):
    return sorted({f["code"] for f in a["flags"]})


def test_aud1_segments_and_status():
    ev = [race(), arr("L1", 1, "A", t("06:30")), pon("L1", 2), chk("L1", 3, c("00:10"), t("07:10")),
          arr("L1", 4, "A", c("00:20")), pon("L1", 5), arr("L1", 6, "A", c("00:30"))]
    a = core.clock_audit(ev, "L1")
    assert [s["status"] for s in a["segments"]] == ["initial", "checked", "unchecked"]
    off = float(parse_ts(t("07:10")) - parse_ts(c("00:10")))
    assert a["segments"][1]["checks"] == [{"seq": 3, "offset_seconds": off}]
    assert a["segments"][1]["power_on_seq"] == 2
    assert a["segments"][2]["arrivals"] == 1 and a["segments"][2]["arrivals_unknown_time"] == 1
    assert core.clock_audit(ev, "NOPE") is None


def test_aud1_inconsistent_and_implicit_reset():
    ev = [race(), arr("L1", 1, "A", t("06:30")), chk("L1", 2, t("06:40"), t("06:50"))]
    a = core.clock_audit(ev, "L1")
    seg = a["segments"][0]
    assert seg["status"] == "inconsistent" and seg["implicit_reset"] is True
    assert seg["arrivals_unknown_time"] == 1


def test_aud2_flags():
    ev = [race(), arr("L1", 1, "A", t("06:30")), chk("L1", 2, t("06:40"), t("06:50"))]
    assert "nonzero_check_without_power_on" in codes(core.clock_audit(ev, "L1"))

    ev = [race(), pon("L2", 1), arr("L2", 2, "B", c("00:10"))]
    assert "unchecked_segment_with_arrivals" in codes(core.clock_audit(ev, "L2"))

    ev = [race(), pon("L2", 1), chk("L2", 2, c("00:10"), t("07:10")), chk("L2", 3, c("00:20"), t("07:30"))]
    assert "checks_disagree" in codes(core.clock_audit(ev, "L2"))

    # power_on at 06:50 true time (check: clock 00:20 = 07:10), 10 min before release
    ev = [race(), pon("L2", 1), chk("L2", 2, c("00:20"), t("07:10"))]
    assert "power_on_near_release" in codes(core.clock_audit(ev, "L2"))
    # unchecked power_on: its time is unknown, so no near-release flag
    ev = [race(), pon("L2", 1)]
    assert "power_on_near_release" not in codes(core.clock_audit(ev, "L2"))

    conflicts = [{"dedupe_key": "t:L1:1", "payload": arr("L1", 1, "Z", t("07:00"))}]
    ev = [race(), arr("L1", 1, "A", t("07:30"))]
    assert "conflicting_duplicate" in codes(core.clock_audit(ev, "L1", conflicts))


def test_aud2_clean_timer_has_no_flags():
    ev = [race(), arr("L1", 1, "A", t("07:30")), chk("L1", 2, t("08:00"), t("08:00"))]
    assert codes(core.clock_audit(ev, "L1")) == []


def test_api5_summary_flagged_first():
    ev = [race(), arr("L1", 1, "A", t("07:30")), pon("L2", 1), arr("L2", 2, "B", c("00:10"))]
    s = core.audit_summary(ev)
    assert [x["timer_id"] for x in s] == ["L2", "L1"]
    assert s[0]["flags"] == ["unchecked_segment_with_arrivals"]
