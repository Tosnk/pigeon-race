"""HTTP API (spec section 1). Results are computed from the whole event log on every read."""
import json
import os
import pathlib
from contextlib import asynccontextmanager
from decimal import Decimal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import ValidationError

from app import core, db
from app.models import parse_event


PAGE = pathlib.Path(__file__).parent / "static" / "index.html"
EXAMPLES = {  # shown in /docs so an event can be tried from the browser
    "race": {"type": "race", "race_id": "DEMO-1", "release_at": "2026-06-01T07:00:00Z",
             "entries": [{"ring": "DEMO-A", "loft_id": "DEMO-L1"}], "distances_m": {"DEMO-L1": 60000}},
    "arrival": {"type": "arrival", "timer_id": "DEMO-L1", "seq": 1, "race_id": "DEMO-1", "ring": "DEMO-A",
                "clock": "2026-06-01T08:00:00Z"},
    "power_on": {"type": "power_on", "timer_id": "DEMO-L1", "seq": 2, "clock": "2000-01-01T00:00:00Z"},
    "clock_check": {"type": "clock_check", "timer_id": "DEMO-L1", "seq": 3, "clock": "2000-01-01T01:00:00Z",
                    "true_time": "2026-06-01T10:00:00Z"},
    "ring_replaced": {"type": "ring_replaced", "old_ring": "DEMO-A", "new_ring": "DEMO-B"},
}
EVENT_BODY = {"requestBody": {"required": True, "content": {"application/json": {
    "schema": {"type": "object"}, "examples": {k: {"value": v} for k, v in EXAMPLES.items()}}}}}


def create_app(database_url: str | None = None) -> FastAPI:
    url = database_url or os.environ["DATABASE_URL"]

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.pool = db.open_pool(url)
        yield
        app.state.pool.close()

    app = FastAPI(title="Pigeon race season", lifespan=lifespan)

    @app.get("/", include_in_schema=False)
    def page():
        return FileResponse(PAGE)

    @app.post("/events", openapi_extra=EVENT_BODY)
    async def post_event(request: Request):
        body = await request.body()
        try:
            raw = json.loads(body, parse_float=Decimal)
            ev = parse_event(raw)
        except ValidationError as e:
            return JSONResponse({"detail": json.loads(e.json(include_url=False))}, status_code=422)
        except (ValueError, TypeError, RecursionError) as e:
            return JSONResponse({"detail": str(e)}, status_code=422)
        return {"status": db.insert_event(request.app.state.pool, ev)}

    @app.get("/races/{race_id:path}/results")
    def results(race_id: str, request: Request):
        res = core.compute_results(db.load_events(request.app.state.pool), race_id)
        if res is None:
            return JSONResponse({"detail": "race not found"}, status_code=404)
        # speeds written with exactly two decimals, e.g. 1000.00 (API-3)
        body = "[" + ", ".join(
            '{"ring": %s, "speed_m_per_min": %s}' % (json.dumps(ring), s) for ring, s in res) + "]"
        return Response(body, media_type="application/json")

    @app.get("/races")
    def races(request: Request):
        evs = db.load_events(request.app.state.pool)
        return [{"race_id": e["race_id"], "release_at": e["release_at"], "entries": len(e["entries"])}
                for e in evs if e["type"] == "race"]

    @app.get("/timers/{timer_id:path}/clock-audit")
    def timer_audit(timer_id: str, request: Request):
        pool = request.app.state.pool
        a = core.clock_audit(db.load_events(pool), timer_id, db.load_conflicts(pool))
        if a is None:
            return JSONResponse({"detail": "timer not found"}, status_code=404)
        return a

    @app.get("/clock-audit")
    def audit(request: Request):
        pool = request.app.state.pool
        return core.audit_summary(db.load_events(pool), db.load_conflicts(pool))

    @app.get("/health")
    def health(request: Request):
        return {"status": "ok"} if db.ping(request.app.state.pool) else JSONResponse({"status": "db"}, 503)

    return app

