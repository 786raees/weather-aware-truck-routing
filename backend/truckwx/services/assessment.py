"""Score the browser-held route set for one departure, load and interval (ARCHITECTURE §1.1).

sample → ETA → forecast hour → classify → summarise → rank → explain. The routes come from
the request body, so re-scoring for a new load or interval never calls the routing API, and
a load change reuses the cached weather (FR-04, FR-12).
"""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, tzinfo
from typing import Any

from truckwx.domain.classify import classify
from truckwx.domain.explain import Explanation, explain
from truckwx.domain.forecast import SlotWeather, slot_weather
from truckwx.domain.recommend import Recommendation, recommend
from truckwx.domain.risk import Classification, UnknownReason
from truckwx.domain.sampling import Checkpoint, sample_route
from truckwx.domain.summary import RouteSummary, summarize
from truckwx.services.deadline import Deadline
from truckwx.services.weather import Failure, Priority, Result, cache_key, get_series

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RouteAssessment:
    id: str
    checkpoints: tuple[Checkpoint, ...]
    # The forecast for each checkpoint's hour; None when there is none (UNKNOWN).
    weather: tuple[SlotWeather | None, ...]
    risks: tuple[Classification, ...]
    summary: RouteSummary


@dataclass(frozen=True, slots=True)
class Assessment:
    routes: tuple[RouteAssessment, ...]
    recommendation: Recommendation
    explanation: Explanation


def _score(
    checkpoint: Checkpoint, result: Result, load_lb: int
) -> tuple[SlotWeather | None, Classification]:
    if isinstance(result, Failure):  # an error or our quota guard: no forecast to judge
        return None, Classification.unknown(UnknownReason.FORECAST_UNAVAILABLE)
    slot = slot_weather(result, checkpoint.eta)
    if isinstance(slot, UnknownReason):
        return None, Classification.unknown(slot)
    return slot, classify(slot.sample(), load_lb)


def assess(
    routes: Sequence[Mapping[str, Any]],
    departure: datetime,
    tz: tzinfo,
    load_lb: int,
    interval_mi: int,
    deadline: Deadline,
) -> Assessment:
    """Assess routes in label order (A, B, C), each as `/routes` returned it.

    Weather failures make UNKNOWN checkpoints, never an error (NFR-R3). Raises
    `SearchDeadlineExceeded` when the deadline runs out.
    """
    sampled = []
    for route in routes:
        result = sample_route(
            route["coordinates"],
            route["cum_s"],
            route["length_mi"],
            route["duration_s"],
            interval_mi,
            departure,
        )
        if result.length_scale_out_of_range:
            # FR-08: still served; the scale keeps mile markers on the provider's length.
            logger.warning(
                "route %s: polyline/provider length %.4f", route["id"], result.length_scale
            )
        sampled.append(result.checkpoints)
    # One fetch for every route: points the routes share (the origin, at least) go out once.
    series = get_series(
        ((c.lat, c.lon) for checkpoints in sampled for c in checkpoints),
        deadline,
        Priority.CHECKPOINT,
    )
    assessed = []
    for route, checkpoints in zip(routes, sampled, strict=True):
        scored = [_score(c, series[cache_key(c.lat, c.lon)], load_lb) for c in checkpoints]
        risks = tuple(risk for _, risk in scored)
        assessed.append(
            RouteAssessment(
                id=route["id"],
                checkpoints=checkpoints,
                weather=tuple(slot for slot, _ in scored),
                risks=risks,
                summary=summarize(checkpoints, risks, route["duration_s"]),
            )
        )
    summaries = [route.summary for route in assessed]
    recommendation = recommend(summaries)
    return Assessment(
        routes=tuple(assessed),
        recommendation=recommendation,
        explanation=explain(summaries, recommendation, interval_mi, load_lb, tz),
    )
