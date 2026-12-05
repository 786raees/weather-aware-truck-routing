"""ETA along a route from the provider's per-vertex travel times (FR-07).

ETAs are interpolated from the route's own time profile, never distance divided by an
assumed speed. Time is always passed in (rule.md section 6).
"""

import math
import operator
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from truckwx.domain.geometry import locate


def require_aware(t: datetime) -> None:
    """Reject a naive datetime: every instant in the app carries its offset (rule.md §6)."""
    if t.utcoffset() is None:
        raise ValueError(f"naive datetime {t.isoformat()}: pass a timezone-aware datetime")


@dataclass(frozen=True, slots=True)
class TimeProfile:
    """Seconds from departure at each route vertex, against that vertex's mile marker."""

    miles: Sequence[float]
    seconds: Sequence[float]

    def __post_init__(self) -> None:
        if len(self.miles) != len(self.seconds) or len(self.miles) < 2:
            raise ValueError("miles and seconds must be parallel, with at least two vertices")
        for name, values in (("miles", self.miles), ("seconds", self.seconds)):
            if not all(map(math.isfinite, values)):
                raise ValueError(f"{name} must be finite")
            if not all(map(operator.le, values, values[1:])):
                raise ValueError(f"{name} must be non-decreasing")
        if self.seconds[0] != 0:
            raise ValueError("seconds must start at 0, the departure")


def seconds_at_mile(profile: TimeProfile, mile: float) -> float:
    """Travel time from departure to `mile`, linear between the two enclosing vertices."""
    i, f = locate(profile.miles, mile)
    s0, s1 = profile.seconds[i], profile.seconds[i + 1]
    return s0 + f * (s1 - s0)


def eta_at(departure: datetime, seconds: float) -> datetime:
    """The instant `seconds` after an aware `departure`, as a UTC datetime.

    Domain datetimes are UTC: Python adds to, compares and subtracts datetimes that share an
    IANA tzinfo by wall clock, which is off by an hour across DST. Only the API converts
    them to the trip zone, when serializing.
    """
    require_aware(departure)
    return departure.astimezone(UTC) + timedelta(seconds=seconds)
