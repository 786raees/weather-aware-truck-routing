"""One route's risk summary (FR-12, FR-15), built from its checkpoints and their risk.

Each checkpoint stands for its attributed miles (A-14), so miles per level, including
UNKNOWN, add up to the route length. UNKNOWN miles are kept out of the average (A-16).
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from itertools import groupby

from truckwx.domain.risk import Classification, Driver, RiskLevel
from truckwx.domain.sampling import Checkpoint
from truckwx.domain.thresholds import (
    AVG_RISK_DECIMALS,
    MILES_DECIMALS,
    MIN_SHOWN_MI,
    MIN_SHOWN_PCT,
    PERCENT_DECIMALS,
    SHARE_DECIMALS,
)
from truckwx.domain.units import SECONDS_PER_MINUTE


def round_half_up(value: float, decimals: int = 0) -> float:
    """The domain's one rounding rule for ranked and shown values: a half rounds up.

    It rounds the value as Python prints it, so 2.5 min is 3 min and 0.145 is 0.15 (the
    built-in round() sends halves to the even digit and works on the binary value).
    """
    step = Decimal(1).scaleb(-decimals)
    return float(Decimal(repr(value)).quantize(step, rounding=ROUND_HALF_UP))


def round_mi(miles: float) -> float:
    """Miles at the precision they are ranked and shown at (FR-13)."""
    return round_half_up(miles, MILES_DECIMALS)


def shown_mi(miles: float) -> float:
    """A mile amount as ranked and shown: zero only when it is zero (safety first).

    A No Travel checkpoint owning 0.04 mi shows and ranks as 0.1 mi, never as a clean 0,
    so the miles agree with its No Travel stretch and worst level.
    """
    return 0.0 if miles == 0 else max(MIN_SHOWN_MI, round_mi(miles))


def shown_pct(share: float) -> float:
    """A share of miles as a percentage at PERCENT_DECIMALS, as compared and shown.

    0% and 100% only when exact (safety first, like shown_mi): 0.04% shows as 0.1% and a
    partial 99.96% as 99.9%.
    """
    if share in (0, 1):
        return 100.0 * share
    return min(
        100 - MIN_SHOWN_PCT, max(MIN_SHOWN_PCT, round_half_up(100 * share, PERCENT_DECIMALS))
    )


def round_minutes(seconds: float) -> int:
    """A duration in the whole minutes it is shown in."""
    return int(round_half_up(seconds / SECONDS_PER_MINUTE))


@dataclass(frozen=True, slots=True)
class Place:
    """A checkpoint's mile marker, its UTC ETA and what set its level there."""

    mile: float
    eta: datetime
    drivers: tuple[Driver, ...]
    load_escalated: bool


@dataclass(frozen=True, slots=True)
class NoTravelStretch:
    """A run of adjacent No Travel checkpoints (FR-15).

    The mile range is the road those checkpoints own (their attribution boundaries). The
    ETA window runs from the first checkpoint's ETA to the last checkpoint's ETA; it is not
    interpolated out to the ends of the mile range.
    """

    start_mi: float
    end_mi: float
    first_eta: datetime
    last_eta: datetime
    # Every variable that set No Travel somewhere in the run, in `Driver` order.
    causes: tuple[Driver, ...]
    # A load rule raised some checkpoint of the run to No Travel (FR-10).
    load_escalated: bool


@dataclass(frozen=True, slots=True)
class RouteSummary:
    duration_s: float
    # Every RiskLevel, mapped to the miles its checkpoints stand for (0 when it does not occur).
    miles_by_level: Mapping[RiskLevel, float]
    unknown_mi: float
    # Mile-weighted mean of the A-15 scores over known miles, rounded to AVG_RISK_DECIMALS;
    # None when no mile is known.
    avg_risk: float | None
    # The first checkpoint at each level that occurs on the route.
    first_at: Mapping[RiskLevel, Place]
    no_travel_stretches: tuple[NoTravelStretch, ...]

    @property
    def length_mi(self) -> float:
        return math.fsum((*self.miles_by_level.values(), self.unknown_mi))

    @property
    def coverage(self) -> float:
        """Share of miles that have a risk level (not UNKNOWN)."""
        return math.fsum(self.miles_by_level.values()) / self.length_mi

    @property
    def unknown_share(self) -> float:
        """UNKNOWN share at SHARE_DECIMALS, only for the low-confidence bound.

        Rounding keeps floating-point error from crossing the bound; it is not used for
        shown shares, where 0.001 mi of 3,000 mi would round to zero.
        """
        return round_half_up(self.unknown_mi / self.length_mi, SHARE_DECIMALS)

    @property
    def unknown_pct(self) -> float:
        """UNKNOWN miles as a percentage, as compared and shown (see shown_pct)."""
        return shown_pct(self.unknown_mi / self.length_mi)

    @property
    def unknown_pct_whole(self) -> int:
        """UNKNOWN miles as a whole percentage, shown only where it does not mislead.

        It can read 0 or 100 when the share is not exactly that; the explanation then
        shows `unknown_pct` with one decimal instead.
        """
        return int(round_half_up(100 * self.unknown_mi / self.length_mi))

    @property
    def duration_min(self) -> int:
        """Travel time in the whole minutes that are shown."""
        return round_minutes(self.duration_s)

    @property
    def worst(self) -> tuple[RiskLevel, Place] | None:
        """The highest level on the route and where it first occurs; None when all UNKNOWN."""
        if not self.first_at:
            return None
        level = max(self.first_at)
        return level, self.first_at[level]


def summarize(
    checkpoints: Sequence[Checkpoint], risks: Sequence[Classification], duration_s: float
) -> RouteSummary:
    """Summarise a route from its checkpoints (in route order) and their parallel risks."""
    if not checkpoints:
        raise ValueError("a route has at least one checkpoint")
    if not (math.isfinite(duration_s) and duration_s >= 0):
        raise ValueError("duration_s must be a finite, non-negative number of seconds")
    pairs = list(zip(checkpoints, risks, strict=True))
    # Every share and average divides by the length; "not > 0" also rejects NaN.
    if not math.fsum(c.attributed_mi for c in checkpoints) > 0:
        raise ValueError("the checkpoints must stand for a positive number of miles")
    miles = {
        level: math.fsum(c.attributed_mi for c, r in pairs if r.level is level)
        for level in RiskLevel
    }
    known_mi = math.fsum(miles.values())
    avg_risk = None
    if known_mi > 0:
        weighted = math.fsum(level * mi for level, mi in miles.items())
        avg_risk = round_half_up(weighted / known_mi, AVG_RISK_DECIMALS)
    first_at: dict[RiskLevel, Place] = {}
    for c, r in pairs:
        if r.level is not None:
            first_at.setdefault(r.level, Place(c.mile, c.eta, r.drivers, r.load_escalated))
    return RouteSummary(
        duration_s=duration_s,
        miles_by_level=miles,
        unknown_mi=math.fsum(c.attributed_mi for c, r in pairs if r.level is None),
        avg_risk=avg_risk,
        first_at=first_at,
        no_travel_stretches=_no_travel_stretches(pairs),
    )


def _no_travel_stretches(
    pairs: Sequence[tuple[Checkpoint, Classification]],
) -> tuple[NoTravelStretch, ...]:
    stretches = []
    for is_no_travel, group in groupby(pairs, key=lambda p: p[1].level is RiskLevel.NO_TRAVEL):
        if not is_no_travel:
            continue
        run = list(group)
        first, last = run[0][0], run[-1][0]
        drivers = {d for _, r in run for d in r.drivers}
        stretches.append(
            NoTravelStretch(
                start_mi=first.stretch_start_mi,
                end_mi=last.stretch_end_mi,
                first_eta=first.eta,
                last_eta=last.eta,
                causes=tuple(d for d in Driver if d in drivers),
                load_escalated=any(r.load_escalated for _, r in run),
            )
        )
    return tuple(stretches)
