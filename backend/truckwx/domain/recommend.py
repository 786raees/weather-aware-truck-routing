"""Rank routes by the rule.md section 7 sort key and decide the verdict (FR-13, FR-15)."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from truckwx.domain.risk import RiskLevel
from truckwx.domain.summary import RouteSummary, shown_mi
from truckwx.domain.thresholds import LOW_CONFIDENCE_UNKNOWN_SHARE


class DecidingKey(StrEnum):
    """The first sort-key field on which the winner beats another route."""

    # The other route has no forecast at all, so it is never compared on weather (A-16).
    NO_FORECAST = "no_forecast"
    NO_TRAVEL = "no_travel"
    SEVERE = "severe"
    HIGH = "high"
    AVG_RISK = "avg_risk"
    DURATION = "duration"
    # Every field ties; the earlier label (A before B before C) wins.
    TIE = "tie"


class State(StrEnum):
    RECOMMENDED = "recommended"
    # The best route has No Travel miles, so every route with a forecast has them: it is
    # "Least risk", never "Recommended" (FR-15), even when a no-forecast route ranks below.
    LEAST_RISK = "least_risk"
    # Every checkpoint of every route is UNKNOWN: routes are shown by travel time only.
    WITHHELD = "withheld"


# (no forecast, No Travel mi, Severe mi, High mi, average risk, duration s, label index).
SortKey = tuple[bool, float, float, float, float, float, int]

# The DecidingKey of each SortKey field before the label index, in order.
_FIELDS = (
    DecidingKey.NO_FORECAST,
    DecidingKey.NO_TRAVEL,
    DecidingKey.SEVERE,
    DecidingKey.HIGH,
    DecidingKey.AVG_RISK,
    DecidingKey.DURATION,
)


def sort_key(summary: RouteSummary, label_index: int) -> SortKey:
    """Lower sorts first. UNKNOWN miles count in no field (A-16).

    Expects a summary from `summarize`, whose average risk is already rounded to
    AVG_RISK_DECIMALS, the precision it is ranked and shown at.

    A route with no known mile sorts after every route with any forecast, whatever their
    miles (A-16, R5): its zero No Travel, Severe and High miles say nothing about its risk.
    """
    miles = summary.miles_by_level
    no_forecast = summary.avg_risk is None
    # Any constant works: a no-forecast route only ever meets other no-forecast routes here.
    avg_key = math.inf if summary.avg_risk is None else summary.avg_risk
    return (
        no_forecast,
        shown_mi(miles[RiskLevel.NO_TRAVEL]),
        shown_mi(miles[RiskLevel.SEVERE]),
        shown_mi(miles[RiskLevel.HIGH]),
        avg_key,
        summary.duration_s,
        label_index,
    )


def deciding_key(winner: SortKey, other: SortKey) -> DecidingKey:
    """The first field whose values differ; TIE when only the label index separates them."""
    # strict=False: the label index has no DecidingKey of its own.
    for key, won, lost in zip(_FIELDS, winner, other, strict=False):
        if won != lost:
            return key
    return DecidingKey.TIE


@dataclass(frozen=True, slots=True)
class Recommendation:
    # Indices into the summaries, best first.
    order: tuple[int, ...]
    state: State
    # Some route shows more than LOW_CONFIDENCE_UNKNOWN_SHARE of its miles UNKNOWN.
    low_confidence: bool
    # For each route in order[1:], the field that ranked it behind order[0].
    deciding: tuple[DecidingKey, ...]


def recommend(summaries: Sequence[RouteSummary]) -> Recommendation:
    """Rank routes given in label order (A, B, C, ...)."""
    if not summaries:
        raise ValueError("no routes to rank")
    keys = [sort_key(s, i) for i, s in enumerate(summaries)]
    order = tuple(sorted(range(len(keys)), key=keys.__getitem__))
    winner = summaries[order[0]]
    if winner.avg_risk is None:
        # A no-forecast route only wins when every route has no forecast.
        state = State.WITHHELD
    # The same rounded No Travel miles that rank the routes and that the cards show.
    elif shown_mi(winner.miles_by_level[RiskLevel.NO_TRAVEL]) > 0:
        state = State.LEAST_RISK
    else:
        state = State.RECOMMENDED
    return Recommendation(
        order=order,
        state=state,
        # Decided on the shown percentage, so the card and the flag never disagree.
        low_confidence=any(s.unknown_pct > 100 * LOW_CONFIDENCE_UNKNOWN_SHARE for s in summaries),
        deciding=tuple(deciding_key(keys[order[0]], keys[i]) for i in order[1:]),
    )
