"""HTTP + PostgreSQL. Uses a separate database (TEST_DATABASE_URL), never the live one."""
import json
import os

import pytest

pytest.importorskip("psycopg")
if not os.environ.get("TEST_DATABASE_URL"):
    pytest.skip("TEST_DATABASE_URL not set (run inside docker compose)", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

from app import db  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.helpers import arr, c, chk, pon, race, rep, t  # noqa: E402


@pytest.fixture()
def client():
    url = os.environ["TEST_DATABASE_URL"]
    db.ensure_database(url)
    app = create_app(url)
    with TestClient(app) as cl:
        db.reset(app.state.pool)
        yield cl


def post(cl, ev):
    return cl.post("/events", content=json.dumps(ev), headers={"content-type": "application/json"})


def test_api1_post_returns_status(client):
    r = post(client, race())
    assert r.status_code == 200 and r.json() == {"status": "stored"}


def test_api2_invalid_events_are_422_and_not_stored(client):
    bad = [
        "not json",
        "[1, 2]",
        {"type": "teleport"},
        {"type": "arrival", "timer_id": "L1", "seq": 1, "race_id": "R1", "ring": "A"},
        {"type": "arrival", "timer_id": "L1", "seq": "x", "race_id": "R1", "ring": "A", "clock": t("07:00")},
        {"type": "arrival", "timer_id": "L1", "seq": 1, "race_id": "R1", "ring": "A", "clock": "yesterday"},
        {"type": "race", "race_id": "R1", "release_at": t("07:00"), "entries": [{"ring": "A"}], "distances_m": {}},
    ]
    for b in bad:
        body = b if isinstance(b, str) else json.dumps(b)
        r = client.post("/events", content=body, headers={"content-type": "application/json"})
        assert r.status_code == 422, b
    assert client.get("/races").json() == []


def test_api3_results_format_404_and_empty(client):
    assert client.get("/races/R1/results").status_code == 404
    post(client, race())
    r = client.get("/races/R1/results")
    assert r.status_code == 200 and r.json() == []
    post(client, arr("L1", 1, "A", t("07:30")))
    r = client.get("/races/R1/results")
    assert r.text == '[{"ring": "A", "speed_m_per_min": 1000.00}]'
    assert r.headers["content-type"].startswith("application/json")


def test_api4_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_api5_audit_endpoints(client):
    for e in [race(), pon("L2", 1), arr("L2", 2, "B", c("00:10")), arr("L1", 1, "A", t("07:30"))]:
        post(client, e)
    a = client.get("/timers/L2/clock-audit").json()
    assert a["timer_id"] == "L2" and a["segments"][1]["status"] == "unchecked"
    assert client.get("/timers/NOPE/clock-audit").status_code == 404
    s = client.get("/clock-audit").json()
    assert s[0]["timer_id"] == "L2"


def test_api6_races_list(client):
    post(client, race())
    assert client.get("/races").json() == [{"race_id": "R1", "release_at": t("07:00"), "entries": 2}]


def test_ing1_duplicate_is_200_and_stored_once(client):
    e = arr("L1", 1, "A", t("07:30"))
    assert post(client, e).json() == {"status": "stored"}
    assert post(client, e).json() == {"status": "duplicate"}
    # same event, different serialization of the same instant and a numeric-looking id
    e2 = dict(e, clock="2026-06-01T09:30:00+02:00")
    assert post(client, e2).json() == {"status": "duplicate"}


def test_ing2_conflict_is_200_logged_and_ignored(client):
    post(client, race())
    post(client, arr("L1", 1, "A", t("07:30")))
    r = post(client, arr("L1", 1, "A", t("07:15")))
    assert r.status_code == 200 and r.json() == {"status": "conflict"}
    assert client.get("/races/R1/results").json() == [{"ring": "A", "speed_m_per_min": 1000.0}]
    flags = [f["code"] for f in client.get("/timers/L1/clock-audit").json()["flags"]]
    assert "conflicting_duplicate" in flags


def test_ing3_swapped_ring_replaced_is_duplicate(client):
    assert post(client, rep("A", "B")).json() == {"status": "stored"}
    assert post(client, rep("B", "A")).json() == {"status": "duplicate"}


def test_ing4_arrival_before_race(client):
    post(client, arr("L1", 1, "A", t("07:30")))
    assert client.get("/races/R1/results").status_code == 404
    post(client, race())
    assert client.get("/races/R1/results").json() == [{"ring": "A", "speed_m_per_min": 1000.0}]


def test_ing5_numeric_ids_and_decimal_distance(client):
    post(client, {"type": "race", "race_id": 7, "release_at": t("07:00"),
                  "entries": [{"ring": 101, "loft_id": 1}], "distances_m": {"1": 1000.1}})
    post(client, {"type": "arrival", "timer_id": 1, "seq": 1, "race_id": 7, "ring": 101, "clock": t("07:01")})
    assert client.get("/races/7/results").text == '[{"ring": "101", "speed_m_per_min": 1000.10}]'


def test_ing6_events_survive_a_new_app_instance(client):
    post(client, race())
    post(client, arr("L1", 1, "A", t("07:30")))
    app2 = create_app(os.environ["TEST_DATABASE_URL"])
    with TestClient(app2) as cl2:
        assert cl2.get("/races/R1/results").json() == [{"ring": "A", "speed_m_per_min": 1000.0}]


def test_clk3_late_check_changes_later_read(client):
    for e in [race(), pon("L1", 1), arr("L1", 2, "A", c("00:40"))]:
        post(client, e)
    assert client.get("/races/R1/results").json() == []
    post(client, chk("L1", 3, c("01:00"), t("07:50")))
    assert client.get("/races/R1/results").json() == [{"ring": "A", "speed_m_per_min": 1000.0}]


def test_ing7_unstorable_text_is_422_not_500(client):
    bad = ['{"type":"ring_replaced","old_ring":"a\\u0000","new_ring":"b"}',
           '{"type":"ring_replaced","old_ring":"\\ud800","new_ring":"b"}',
           "[" * 200_000]
    for body in bad:
        r = client.post("/events", content=body, headers={"content-type": "application/json"})
        assert r.status_code == 422, body[:60]
    ok = '{"type":"ring_replaced","old_ring":"\\ud83d\\udd4a","new_ring":"b"}'  # a valid pair (dove) is fine
    assert client.post("/events", content=ok, headers={"content-type": "application/json"}).status_code == 200


def test_api7_page_is_self_contained_and_explains_every_flag(client):
    r = client.get("/")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert "http://" not in r.text and "https://" not in r.text  # works offline
    assert "innerHTML" not in r.text  # ids come from outside: text only
    from app import core
    import inspect
    import re
    for code in re.findall(r'"code": "(\w+)"', inspect.getsource(core.clock_audit)):
        assert code + ":" in r.text, code


def test_api7_docs_examples_are_valid_events(client):
    from app.main import EXAMPLES
    for ev in EXAMPLES.values():
        assert post(client, ev).status_code == 200
    assert client.get("/races/DEMO-1/results").json() == [{"ring": "DEMO-A", "speed_m_per_min": 1000.0}]


def test_ing7_extreme_values_are_422(client):
    ok = {"L1": 1000, "L2": 1000}
    bad = [race(race_id="x" * 501), race(distances=dict(ok, L1=-1)), race(distances=dict(ok, L1=10 ** 10)),
           arr("t" * 6000, 1, "A", t("07:30"))]
    for e in bad:
        assert post(client, e).status_code == 422
    body = json.dumps(race()).replace("30000", "1e-999999999")
    assert client.post("/events", content=body).status_code == 422


def test_api3_ids_with_a_slash_are_reachable(client):
    for e in [race("2026/01"), arr("L1", 1, "A", t("07:30"), "2026/01"), pon("T/1", 1)]:
        assert post(client, e).status_code == 200
    assert client.get("/races/2026%2F01/results").json() == [{"ring": "A", "speed_m_per_min": 1000.0}]
    assert client.get("/timers/T%2F1/clock-audit").json()["timer_id"] == "T/1"
