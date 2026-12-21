"""Event validation (spec API-2, ING-5). Output is the normalized payload stored in the DB."""
import json
from decimal import Decimal
from typing import Annotated, List, Literal, Union

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, TypeAdapter, field_validator

from app.timeparse import parse_ts

MAX_ID = 500  # characters; a longer key would not fit a PostgreSQL index
MAX_METERS = 10 ** 9


def _distance(v: Decimal) -> Decimal:
    if not 0 <= v <= MAX_METERS or v.as_tuple().exponent < -30:
        raise ValueError("distance must be between 0 and 10^9 m")
    return v


class _Base(BaseModel):
    model_config = ConfigDict(coerce_numbers_to_str=True, extra="ignore")


def _time(v):
    parse_ts(v)  # raises ValueError -> 422
    return v


def _times(*names):
    return field_validator(*names)(lambda cls, v: _time(v))


class Entry(_Base):
    ring: str
    loft_id: str


class Race(_Base):
    type: Literal["race"]
    race_id: str
    release_at: str
    entries: List[Entry]
    distances_m: dict[str, Annotated[Decimal, AfterValidator(_distance)]]
    check_times = _times("release_at")


class Arrival(_Base):
    type: Literal["arrival"]
    timer_id: str
    seq: int
    race_id: str
    ring: str
    clock: str
    check_times = _times("clock")


class PowerOn(_Base):
    type: Literal["power_on"]
    timer_id: str
    seq: int
    clock: str
    check_times = _times("clock")


class ClockCheck(_Base):
    type: Literal["clock_check"]
    timer_id: str
    seq: int
    clock: str
    true_time: str
    check_times = _times("clock", "true_time")


class RingReplaced(_Base):
    type: Literal["ring_replaced"]
    old_ring: str
    new_ring: str


Event = Annotated[Union[Race, Arrival, PowerOn, ClockCheck, RingReplaced], Field(discriminator="type")]
_adapter = TypeAdapter(Event)


def _too_long(ev) -> bool:
    ids = [ev.get(k) or "" for k in ("race_id", "timer_id", "ring", "old_ring", "new_ring")]
    ids += [x for en in ev.get("entries", []) for x in en.values()] + list(ev.get("distances_m", {}))
    return any(len(x) > MAX_ID for x in ids)


def _has_nul(v) -> bool:
    if isinstance(v, dict):
        return any(_has_nul(k) or _has_nul(x) for k, x in v.items())
    if isinstance(v, list):
        return any(_has_nul(x) for x in v)
    return isinstance(v, str) and "\x00" in v


def parse_event(raw) -> dict:
    """Validate one event; return the normalized dict (Decimals become strings). Raises ValueError."""
    if not isinstance(raw, dict):
        raise ValueError("event must be a JSON object")
    ev = _adapter.validate_python(raw).model_dump(mode="json")
    if _too_long(ev):
        raise ValueError(f"an id is longer than {MAX_ID} characters")
    if _has_nul(ev):  # PostgreSQL text and jsonb cannot hold it (ING-7)
        raise ValueError("text must not contain U+0000")
    json.dumps(ev, ensure_ascii=False).encode("utf-8")  # a lone surrogate raises UnicodeEncodeError (a ValueError) -> 422
    return ev
