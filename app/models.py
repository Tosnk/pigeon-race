"""Event validation (spec API-2, ING-5). Output is the normalized payload stored in the DB."""
from decimal import Decimal
from typing import Annotated, List, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator

from app.timeparse import parse_ts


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
    distances_m: dict[str, Decimal]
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


def parse_event(raw) -> dict:
    """Validate one event; return the normalized dict (Decimals become strings). Raises ValueError."""
    if not isinstance(raw, dict):
        raise ValueError("event must be a JSON object")
    return _adapter.validate_python(raw).model_dump(mode="json")
