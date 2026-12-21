"""Exact ISO 8601 parsing (spec ING-5): seconds since the Unix epoch as a Fraction, no rounding."""
import re
from datetime import date
from fractions import Fraction

_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[Tt ](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d+))?)?([Zz]|[+-]\d{2}:?\d{2})?$")
_EPOCH = date(1970, 1, 1).toordinal()


def parse_ts(s: str) -> Fraction:
    if not isinstance(s, str):
        raise ValueError("time must be a string")
    m = _RE.match(s.strip())
    if not m:
        raise ValueError(f"not an ISO 8601 UTC time: {s!r}")
    y, mo, d, h, mi, sec, frac, tz = m.groups()
    h, mi, sec = int(h), int(mi), int(sec or 0)
    if h > 23 or mi > 59 or sec > 59:
        raise ValueError(f"time out of range: {s!r}")
    days = date(int(y), int(mo), int(d)).toordinal() - _EPOCH  # raises ValueError on a bad date
    total = Fraction(days * 86400 + h * 3600 + mi * 60 + sec)
    if frac:
        total += Fraction(int(frac), 10 ** len(frac))
    if tz and tz not in ("Z", "z"):  # no zone means UTC
        sign = 1 if tz[0] == "+" else -1
        th, tm = int(tz[1:3]), int(tz[-2:])
        total -= sign * (th * 3600 + tm * 60)
    return total
