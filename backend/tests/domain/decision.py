"""Hand-built checkpoints, risks and summaries for the summary/recommend/explain tests."""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from types import MappingProxyType

from truckwx.domain.risk import Classification, Driver, RiskLevel, UnknownReason
from truckwx.domain.sampling import Checkpoint, attributed_miles, stretch_bounds
from truckwx.domain.summary import Place, RouteSummary, round_half_up, summarize
from truckwx.domain.thresholds import AVG_RISK_DECIMALS, DEFAULT_INTERVAL_MI
from truckwx.domain.units import SECONDS_PER_HOUR, SECONDS_PER_MINUTE

DEPARTURE = datetime(2026, 12, 8, 14, 0, tzinfo=UTC)  # a Tuesday
SPEED_MPH = 60.0
DURATION_S = 10 * SECONDS_PER_HOUR  # default for hand-built summaries

L, M, H, S, NT = (
    RiskLevel.LOW,
    RiskLevel.MODERATE,
    RiskLevel.HIGH,
    RiskLevel.SEVERE,
    RiskLevel.NO_TRAVEL,
)
U = None  # UNKNOWN


def risk(
    level: RiskLevel | None,
    drivers: tuple[Driver, ...] = (Driver.WIND,),
    load_escalated: bool = False,
) -> Classification:
    if level is None:
        return Classification.unknown(UnknownReason.FORECAST_UNAVAILABLE)
    return Classification(
        level=level,
        wind_level=level,
        rain_level=RiskLevel.LOW,
        snow_level=RiskLevel.LOW,
        drivers=drivers,
        load_escalated=load_escalated,
        wind_load_escalated=load_escalated,
        unknown_reason=None,
    )


def eta(mile: float, departure: datetime = DEPARTURE) -> datetime:
    return departure + timedelta(hours=mile / SPEED_MPH)


def checkpoints(marks: Sequence[float], departure: datetime = DEPARTURE) -> list[Checkpoint]:
    """Checkpoints at `marks`, driven at a constant SPEED_MPH (positions are irrelevant)."""
    bounds = stretch_bounds(marks)
    return [
        Checkpoint(i, mile, -100.0, 30.0, eta(mile, departure), attr, bounds[i], bounds[i + 1])
        for i, (mile, attr) in enumerate(zip(marks, attributed_miles(marks), strict=True))
    ]


def levels(*runs: tuple[RiskLevel | None, int]) -> list[RiskLevel | None]:
    """Expand `(level, count)` runs into one level per checkpoint."""
    return [level for level, count in runs for _ in range(count)]


def route(
    per_checkpoint: Sequence[RiskLevel | None],
    interval_mi: float = DEFAULT_INTERVAL_MI,
    extra_minutes: float = 0,
    departure: datetime = DEPARTURE,
    causes: Mapping[int, Classification] = MappingProxyType({}),
) -> RouteSummary:
    """Summary of a route with one checkpoint per level, `interval_mi` apart.

    Its duration is the drive at SPEED_MPH plus `extra_minutes`. Checkpoints are set by wind
    unless `causes` gives their risk by index.
    """
    marks = [i * interval_mi for i in range(len(per_checkpoint))]
    duration_s = marks[-1] / SPEED_MPH * SECONDS_PER_HOUR + extra_minutes * SECONDS_PER_MINUTE
    risks = [causes.get(i, risk(x)) for i, x in enumerate(per_checkpoint)]
    return summarize(checkpoints(marks, departure), risks, duration_s)


def summary(
    nt: float = 0,
    severe: float = 0,
    high: float = 0,
    moderate: float = 0,
    low: float = 0,
    unknown: float = 0,
    duration_s: float = DURATION_S,
    avg: float | None = None,
) -> RouteSummary:
    """A summary built from its miles directly, for ranking tests.

    `avg` defaults to the mile-weighted mean rounded as `summarize` rounds it.
    """
    miles = {L: low, M: moderate, H: high, S: severe, NT: nt}
    known = sum(miles.values())
    if avg is None and known:
        weighted = sum(level * mi for level, mi in miles.items())
        avg = round_half_up(weighted / known, AVG_RISK_DECIMALS)
    place = Place(0.0, DEPARTURE, (Driver.WIND,), False)
    return RouteSummary(
        duration_s=duration_s,
        miles_by_level=miles,
        unknown_mi=unknown,
        avg_risk=avg,
        first_at={level: place for level, mi in miles.items() if mi},
        no_travel_stretches=(),
    )
