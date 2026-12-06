"""TomTom Calculate Route for a fixed 80,000 lb tractor-trailer (ADR-01, ADR-05, §2.3).

Routes are computed for a fully loaded truck, not the user's cargo, so a load change never
re-routes (A-18, C-3). Results are never cached here or anywhere on the server: TomTom's
terms forbid shared caching (ADR-04).
"""

import itertools
import math
import operator
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Final

import httpx
from django.conf import settings

from truckwx.clients import http
from truckwx.clients.errors import NoRouteFound, UpstreamBadResponse
from truckwx.clients.geoapify import EAST, NORTH, SOUTH, WEST
from truckwx.domain.geometry import LonLat, cumulative_miles
from truckwx.domain.thresholds import DURATION_TOLERANCE_S, TRUCK_GROSS_LB
from truckwx.domain.units import KILOGRAMS_PER_POUND, METERS_PER_MILE
from truckwx.services.deadline import Deadline

UPSTREAM: Final = "routing"
TRUCK_GROSS_KG: Final = round(TRUCK_GROSS_LB * KILOGRAMS_PER_POUND)  # 36,287 kg
# Assumption (PRD A-20): a tractor with a 53 ft semitrailer, 72 ft x 8 ft 6 in x 13 ft 6 in.
# Source: FHWA, Federal Size Regulations for Commercial Motor Vehicles (FHWA-HOP-04-022).
# Width is the federal 102 in limit; height is the lowest common state limit (no federal
# one); overall length has no federal limit, so 72 ft is our estimate for a sleeper tractor
# plus the trailer. Each value errs towards the larger truck.
VEHICLE_LENGTH_M: Final = 21.95
VEHICLE_WIDTH_M: Final = 2.59
VEHICLE_HEIGHT_M: Final = 4.11
MAX_ALTERNATIVES: Final = 2  # the best route plus two alternatives: three in one call
PARAMS: Final = {
    "travelMode": "truck",
    "vehicleCommercial": "true",
    "vehicleWeight": str(TRUCK_GROSS_KG),
    "vehicleLength": str(VEHICLE_LENGTH_M),
    "vehicleWidth": str(VEHICLE_WIDTH_M),
    "vehicleHeight": str(VEHICLE_HEIGHT_M),
    "traffic": "false",  # ETAs are planned ahead of time, not from live traffic (A-10)
    "routeRepresentation": "polyline",
    "extendedRouteRepresentation": "travelTime",
    # Road numbers for the route cards, the countries a route crosses (US only, A-08) and
    # its ferries (none: a truck route is driven).
    "sectionType": ["importantRoadStretch", "country", "ferry"],
    "computeTravelTimeFor": "none",
    # Without borderCrossings TomTom may cut through Mexico or Canada (live: Brownsville ->
    # Laredo on MEX-2 through Matamoros). Both are only preferences: live, Isle Royale ->
    # Duluth still takes the ferry, so `_drivable_in_us` checks the answer too.
    "avoid": ["borderCrossings", "ferries"],
}
# Error codes TomTom answers with HTTP 400 when no drivable route exists (verified live: an
# island destination gives NO_ROUTE_FOUND, a point far from any road MAP_MATCHING_FAILURE).
NO_ROUTE_CODES: Final = frozenset({"NO_ROUTE_FOUND", "MAP_MATCHING_FAILURE"})
MAX_ROADS: Final = 2

_client = http.make_client()


@dataclass(frozen=True, slots=True)
class RouteCandidate:
    """One route as TomTom drew it, in internal units."""

    coords: list[LonLat]
    cum_s: list[float]  # seconds from the origin to each vertex, parallel to coords
    length_mi: float
    duration_s: float
    roads: tuple[str, ...]  # the two longest road numbers, in driving order ("I-25 N")
    miles: list[float]  # haversine miles from the origin to each vertex (not scaled)


def _time_profile(progress: Any, miles: Sequence[float]) -> list[float]:  # noqa: ANN401
    """Seconds at every vertex from TomTom's sparse `progress` entries.

    TomTom leaves out vertices whose time is linear between their neighbours, so the gaps
    are filled by distance along the road.
    """
    entries = [(int(e["pointIndex"]), float(e["travelTimeInSeconds"])) for e in progress]
    indexes, seconds = [i for i, _ in entries], [s for _, s in entries]
    if (
        indexes[0] != 0
        or indexes[-1] != len(miles) - 1
        or not all(map(operator.lt, indexes, indexes[1:]))
        or not all(map(math.isfinite, seconds))
        or not all(map(operator.le, seconds, seconds[1:]))
        or seconds[0] != 0
    ):
        raise ValueError("progress must run from the first to the last vertex, forward in time")
    cum_s = [0.0] * len(miles)
    for (i0, s0), (i1, s1) in itertools.pairwise(entries):
        span = miles[i1] - miles[i0]
        for k in range(i0, i1):
            # A zero-length gap (repeated vertices) takes the earlier time.
            cum_s[k] = s0 + (s1 - s0) * (miles[k] - miles[i0]) / span if span else s0
    cum_s[-1] = seconds[-1]
    return cum_s


def _roads(sections: Any, miles: Sequence[float]) -> tuple[str, ...]:  # noqa: ANN401
    """The two road numbers with the most miles of important stretches, in driving order."""
    length: dict[str, float] = {}
    first: dict[str, int] = {}
    for section in sections:
        if section["sectionType"] != "IMPORTANT_ROAD_STRETCH":
            continue
        start, end = int(section["startPointIndex"]), int(section["endPointIndex"])
        for number in section.get("roadNumbers", []):
            text = number["text"]
            length[text] = length.get(text, 0.0) + miles[end] - miles[start]
            first.setdefault(text, start)
    longest = sorted(length, key=length.__getitem__, reverse=True)[:MAX_ROADS]
    return tuple(sorted(longest, key=first.__getitem__))


def _candidate(route: Any) -> RouteCandidate:  # noqa: ANN401 - untrusted JSON, checked here
    # Leg points run on from each other (a via-point appears at the end of one leg and the
    # start of the next), and `pointIndex` counts across all legs.
    coords = [
        (float(p["longitude"]), float(p["latitude"]))
        for leg in route["legs"]
        for p in leg["points"]
    ]
    miles = cumulative_miles(coords)
    summary = route["summary"]
    cum_s = _time_profile(route["progress"], miles)
    duration_s = float(summary["travelTimeInSeconds"])
    if not abs(cum_s[-1] - duration_s) <= DURATION_TOLERANCE_S:  # the arrival ETA (FR-07)
        raise ValueError("progress does not end at the route's travel time")
    return RouteCandidate(
        coords=coords,
        cum_s=cum_s,
        length_mi=float(summary["lengthInMeters"]) / METERS_PER_MILE,
        duration_s=duration_s,
        roads=_roads(route.get("sections", []), miles),
        miles=miles,
    )


def _drivable_in_us(route: Any, coords: Sequence[LonLat]) -> bool:  # noqa: ANN401
    """Safety net behind `avoid`: no ferry, only US country sections, inside the lower-48
    box. A route without country sections is not trusted."""
    sections = route.get("sections", [])
    countries = {s.get("countryCode") for s in sections if s["sectionType"] == "COUNTRY"}
    return (
        countries == {"USA"}
        and not any(s["sectionType"] == "FERRY" for s in sections)
        and all(WEST <= lon <= EAST and SOUTH <= lat <= NORTH for lon, lat in coords)
    )


def _error_code(response: httpx.Response) -> str | None:
    try:
        return str(response.json()["detailedError"]["code"])
    except (ValueError, KeyError, TypeError):
        return None


def calculate(
    waypoints: Sequence[LonLat],
    max_alternatives: int,
    deadline: Deadline,
    *,
    may_retry: Callable[[], bool] | None = lambda: True,
) -> list[RouteCandidate]:
    """Truck routes through `waypoints` (origin, any via-points, destination), best first.

    Routes that leave the US or take a ferry are dropped; when none is left that is
    `NoRouteFound`, so such a via-point try counts as a failed try. `may_retry` decides
    whether the shared client's one retry may be sent; None never retries
    (`http.request`). Raises `NoRouteFound`, the other typed errors from
    `clients/errors.py`, or `SearchDeadlineExceeded`.
    """
    locations = ":".join(f"{lat},{lon}" for lon, lat in waypoints)
    response = http.request(
        _client,
        "GET",
        f"{settings.TOMTOM_BASE_URL}/routing/1/calculateRoute/{locations}/json",
        upstream=UPSTREAM,
        deadline=deadline,
        may_retry=may_retry,
        params={
            **PARAMS,
            "maxAlternatives": str(max_alternatives),
            "key": settings.TOMTOM_API_KEY,
        },
    )
    # Never the body or URL in a message: the URL carries the key.
    if response.status_code == 400 and _error_code(response) in NO_ROUTE_CODES:
        raise NoRouteFound(UPSTREAM, "no drivable route")
    if response.status_code != 200:
        raise UpstreamBadResponse(UPSTREAM, f"answered {response.status_code}")
    try:
        answered = response.json()["routes"]
        parsed = [(route, _candidate(route)) for route in answered]
        routes = [
            candidate for route, candidate in parsed if _drivable_in_us(route, candidate.coords)
        ]
    except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        raise UpstreamBadResponse(UPSTREAM, f"malformed route: {exc!r}") from exc
    if not answered:
        raise UpstreamBadResponse(UPSTREAM, "answered without a route")
    if not routes:
        raise NoRouteFound(UPSTREAM, "every route leaves the US or takes a ferry")
    return routes
