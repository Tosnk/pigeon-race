"""HTTP API (spec section 1). Results are computed from the whole event log on every read."""
import json
import os
from contextlib import asynccontextmanager
from decimal import Decimal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import ValidationError

from app import core, db
from app.models import parse_event


def create_app(database_url: str | None = None) -> FastAPI:
    url = database_url or os.environ["DATABASE_URL"]

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.pool = db.open_pool(url)
        yield
        app.state.pool.close()

    app = FastAPI(title="Pigeon race season", lifespan=lifespan)

    @app.post("/events")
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

    @app.get("/races/{race_id}/results")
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

    @app.get("/timers/{timer_id}/clock-audit")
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

