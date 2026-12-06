"""Deterministic "why this route" text from fixed templates (FR-14, FR-15).

Every number is rounded by the same helpers that round the summary values shown on the
route cards (miles 0.1, average risk 0.01, whole minutes), so a sentence and a card cannot
disagree. Times are shown in the trip's zone, which the caller passes in.
"""

import string
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, tzinfo
from typing import Final

from truckwx.domain.eta import require_aware
from truckwx.domain.recommend import DecidingKey, Recommendation, State
from truckwx.domain.risk import RiskLevel
from truckwx.domain.summary import Place, RouteSummary, round_mi, shown_mi
from truckwx.domain.thresholds import PERCENT_DECIMALS
from truckwx.domain.units import MINUTES_PER_HOUR

# Routes are labelled A, B, C, ... in the order they are given.
LABELS: Final = string.ascii_uppercase
MAX_REASONS: Final = 3
WITHHELD_HEADLINE: Final = "Weather unavailable — routes shown by travel time only."
NO_SAFE_ROUTE: Final = "No route is safe to drive at this departure time."
# Least risk while some route has no forecast: nothing may be claimed about that route.
NO_SAFE_FORECAST_ROUTE: Final = (
    "No route with a forecast is clear of No Travel conditions at this departure time."
)

LEVEL_NAMES: Final = {
    RiskLevel.LOW: "Low",
    RiskLevel.MODERATE: "Moderate",
    RiskLevel.HIGH: "High",
    RiskLevel.SEVERE: "Severe",
    RiskLevel.NO_TRAVEL: "No Travel",
}
_MILES_KEYS: Final = {
    DecidingKey.NO_TRAVEL: RiskLevel.NO_TRAVEL,
    DecidingKey.SEVERE: RiskLevel.SEVERE,
    DecidingKey.HIGH: RiskLevel.HIGH,
}
_WEEKDAYS: Final = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@dataclass(frozen=True, slots=True)
class Explanation:
    headline: str
    # One reason per losing route by rank (at most MAX_REASONS), then the coverage reason,
    # which is never dropped by the cap.
    reasons: tuple[str, ...]
    # The checkpoint interval and load the ranking used; always present.
    basis: str


def explain(
    summaries: Sequence[RouteSummary],
    recommendation: Recommendation,
    interval_mi: int,
    load_lb: int,
    tz: tzinfo,
) -> Explanation:
    """Explain a recommendation for routes given in label order."""
    basis = f"Based on {interval_mi}-mi checkpoints and a {load_lb:,} lb load."
    if recommendation.state is State.WITHHELD:
        return Explanation(WITHHELD_HEADLINE, (), basis)
    text = _Text(summaries, recommendation.order[0], tz)
    losers = zip(
        recommendation.order[1 : MAX_REASONS + 1],
        recommendation.deciding[:MAX_REASONS],
        strict=True,
    )
    reasons = [text.reason(other, key) for other, key in losers]
    reasons += text.coverage(recommendation.order[1:])
    return Explanation(text.headline(recommendation), tuple(reasons), basis)


def _mi(miles: float) -> str:
    # One decimal, as ranked; a whole number drops its ".0".
    return f"{miles:,.1f}".removesuffix(".0")


def _duration(minutes: int) -> str:
    hours, mins = divmod(minutes, MINUTES_PER_HOUR)
    return f"{hours} h {mins:02d} min" if hours else f"{mins} min"


def _time(eta: datetime, tz: tzinfo) -> str:
    # astimezone() would read a naive ETA as the server's local time.
    require_aware(eta)
    # Built by hand so the text does not depend on the process locale.
    t = eta.astimezone(tz)
    meridiem = "AM" if t.hour < 12 else "PM"
    clock = f"{t.hour % 12 or 12}:{t.minute:02d} {meridiem}"
    return f"{_WEEKDAYS[t.weekday()]} {clock} {t.tzname()}"


def _cause(place: Place) -> str:
    # A load rule only ever raises wind, so it is named after the drivers (FR-10).
    rule = " with the load rule" if place.load_escalated else ""
    return " and ".join(place.drivers) + rule


class _Text:
    """Sentences about one winning route against the others."""

    def __init__(self, summaries: Sequence[RouteSummary], winner: int, tz: tzinfo) -> None:
        self.summaries = summaries
        self.winner = winner
        self.tz = tz

    def _route(self, index: int) -> str:
        return f"Route {LABELS[index]}"

    def _at(self, place: Place) -> str:
        return f"mile {_mi(round_mi(place.mile))} ({_time(place.eta, self.tz)}, {_cause(place)})"

    def headline(self, recommendation: Recommendation) -> str:
        w = self._route(self.winner)
        least_risk = recommendation.state is State.LEAST_RISK
        unforecast = any(s.avg_risk is None for s in self.summaries)
        no_safe = NO_SAFE_FORECAST_ROUTE if unforecast else NO_SAFE_ROUTE
        lead = f"{no_safe} " if least_risk else ""
        verdict = "has the least risk" if least_risk else "is recommended"
        deciding = recommendation.deciding
        if not deciding:
            return f"{lead}{w} {verdict}: it is the only route found."
        if deciding[0] is DecidingKey.NO_FORECAST:
            # Every other route has no forecast; only their own reason lines name them (AC 7).
            if least_risk:
                return f"{lead}{w} has the least risk of the routes with a forecast."
            return f"{w} is recommended: it is the only route with a forecast."
        if deciding[0] is DecidingKey.DURATION and set(deciding) <= {
            DecidingKey.DURATION,
            DecidingKey.TIE,
        }:
            return f"{lead}All routes have the same weather risk; {w} is fastest."
        runner = recommendation.order[1]
        return f"{lead}{w} {verdict}: {self._factor(deciding[0], runner)}"

    def _factor(self, key: DecidingKey, runner: int) -> str:
        other = self._route(runner)
        if key in _MILES_KEYS:
            return f"it has fewer miles rated {LEVEL_NAMES[_MILES_KEYS[key]]} than {other}."
        if key is DecidingKey.AVG_RISK:
            return f"it has a lower average risk than {other}."
        if key is DecidingKey.DURATION:
            return f"it has the same weather risk as {other} and is faster."
        return f"it has the same weather risk and travel time as {other} and is listed first."

    def reason(self, loser: int, key: DecidingKey) -> str:
        w, lo = self._route(self.winner), self._route(loser)
        won, lost = self.summaries[self.winner], self.summaries[loser]
        if key in _MILES_KEYS:
            level = _MILES_KEYS[key]
            first = lost.first_at[level]
            return (
                f"{lo} has {_mi(shown_mi(lost.miles_by_level[level]))} mi rated "
                f"{LEVEL_NAMES[level]}, "
                f"first at {self._at(first)}, against "
                f"{_mi(shown_mi(won.miles_by_level[level]))} mi on {w}. "
                f"{self._trade_off(loser)}"
            )
        if key is DecidingKey.NO_FORECAST:
            # No weather claim about a route without forecast: only its travel time.
            return f"{lo} has no forecast for any of its miles. {self._trade_off(loser)}"
        if key is DecidingKey.AVG_RISK:
            assert lost.worst is not None  # it has known miles, or NO_FORECAST would decide
            level, place = lost.worst
            return (
                f"{lo} has an average risk of {lost.avg_risk:.2f} against {won.avg_risk:.2f} "
                f"on {w}, and reaches {LEVEL_NAMES[level]} at {self._at(place)}. "
                f"{self._trade_off(loser)}"
            )
        if key is DecidingKey.DURATION:
            extra = lost.duration_min - won.duration_min
            longer = f"{_duration(extra)} longer" if extra else "under a minute longer"
            return f"{lo} has the same weather risk and is {longer}."
        return f"{lo} has the same weather risk and travel time as {w}, which is listed first."

    def _trade_off(self, loser: int) -> str:
        w = self._route(self.winner)
        won = self.summaries[self.winner].duration_min
        lost = self.summaries[loser].duration_min
        if won > lost:
            return f"{w} is {_duration(won - lost)} longer."
        if won < lost:
            return f"{w} is also {_duration(lost - won)} faster."
        return f"Both take {_duration(won)}."

    def coverage(self, others: Sequence[int]) -> list[str]:
        """The coverage disclosure, when the winner has more UNKNOWN miles than another route.

        Compared at the shown 0.1% (any nonzero share is at least 0.1%), against the
        best-covered route (the higher ranked one on a tie). Shown as whole percentages
        unless those would read the same (10.4% vs 9.6%) or show 0% or 100% for a share
        that is not exactly that.
        """
        if not others:
            return []
        best = min(others, key=lambda i: self.summaries[i].unknown_pct)
        won, other = self.summaries[self.winner], self.summaries[best]
        if won.unknown_pct <= other.unknown_pct:
            return []
        pair = (won, other)
        # A whole 0 or 100 is honest only when the share is exactly that.
        honest = all(
            s.unknown_pct_whole not in (0, 100) or s.unknown_pct_whole == s.unknown_pct
            for s in pair
        )
        if won.unknown_pct_whole != other.unknown_pct_whole and honest:
            won_text, best_text = (str(s.unknown_pct_whole) for s in pair)
        else:
            won_text, best_text = (f"{s.unknown_pct:.{PERCENT_DECIMALS}f}" for s in pair)
        return [
            f"{self._route(self.winner)} has {won_text}% of miles without forecast "
            f"({self._route(best)}: {best_text}%)."
        ]
