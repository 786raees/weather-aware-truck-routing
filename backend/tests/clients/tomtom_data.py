"""Hand-built TomTom Calculate Route bodies (the terms forbid committing real results).

The shapes follow TomTom's documented response, checked against a live answer: points per
leg, a sparse `progress` list counted across all legs, and `IMPORTANT_ROAD_STRETCH`
sections with road numbers. The geometry is synthetic: routes run north along a meridian
and detour sideways, so the share of length two routes have in common is known exactly.
"""

import itertools
import math
from typing import Any

from tests.domain.routes import MILES_PER_DEGREE_LAT
from truckwx.domain.units import METERS_PER_MILE

KEY = "test-tomtom-key-never-shown"
BASE_URL = "https://api.tomtom.com"
URL_PATTERN = r"^https://api\.tomtom\.com/routing/1/calculateRoute/[^/?]+/json\?"
# Verified live: an island destination. A point far from any road answers
# MAP_MATCHING_FAILURE the same way.
NO_ROUTE_BODY = {
    "formatVersion": "0.0.12",
    "detailedError": {
        "message": "Engine error while executing route request: NO_ROUTE_FOUND: No valid "
        "route found",
        "code": "NO_ROUTE_FOUND",
    },
}

# Origin and destination of the synthetic trip: 500 miles due north along 100°W.
LON = -100.0
LAT0 = 33.0
LENGTH_MI = 500.0
STEP_MI = 0.5

LonLat = tuple[float, float]


def _east_deg(miles: float, lat: float) -> float:
    return miles / (MILES_PER_DEGREE_LAT * math.cos(math.radians(lat)))


def path(
    length_mi: float = LENGTH_MI, detours: tuple[tuple[float, float, float], ...] = ()
) -> list[LonLat]:
    """Vertices every STEP_MI north from (LON, LAT0), then the end point.

    Each detour `(from_mi, to_mi, east_mi)` moves the vertices strictly between those miles
    `east_mi` sideways (negative is west), so the route leaves and rejoins the straight line
    with two sideways connectors.
    """
    coords = []
    steps = round(length_mi / STEP_MI)
    for i in range(steps + 1):
        mile = i * STEP_MI
        lat = LAT0 + mile / MILES_PER_DEGREE_LAT
        east = sum(e for start, end, e in detours if start < mile < end)
        coords.append((LON + _east_deg(east, lat), lat))
    return coords


def detour(share: float, east_mi: float = 1.0) -> list[LonLat]:
    """The straight trip with `share` of its length moved `east_mi` sideways, mid-route."""
    start = (1 - share) / 2 * LENGTH_MI
    return path(detours=((start, start + share * LENGTH_MI, east_mi),))


def route(
    coords: list[LonLat],
    duration_s: float,
    *,
    roads: tuple[tuple[str, int, int], ...] = (),
    countries: tuple[tuple[str, int, int], ...] | None = None,
    legs: int = 1,
    length_m: float | None = None,
    progress_every: int = 100,
) -> dict[str, Any]:
    """One TomTom route over `coords` at constant speed.

    `roads` are `(number, startPointIndex, endPointIndex)`; `countries` are
    `(countryCode, startPointIndex, endPointIndex)`, by default one US section. `progress`
    lists every `progress_every`-th vertex plus the last, as TomTom leaves out vertices
    whose time is linear between neighbours. With `legs=2` the points split in two legs sharing the
    middle vertex, like a via-point route.
    """
    n = len(coords)
    miles = [0.0]
    for (lon0, lat0), (lon1, lat1) in itertools.pairwise(coords):
        dx = (lon1 - lon0) * math.cos(math.radians(lat0)) * MILES_PER_DEGREE_LAT
        dy = (lat1 - lat0) * MILES_PER_DEGREE_LAT
        miles.append(miles[-1] + math.hypot(dx, dy))
    indexes = sorted({*range(0, n, progress_every), n - 1})
    progress = [
        {"pointIndex": i, "travelTimeInSeconds": round(duration_s * miles[i] / miles[-1])}
        for i in indexes
    ]
    points = [{"latitude": lat, "longitude": lon} for lon, lat in coords]
    split = n // 2
    leg_points = [points] if legs == 1 else [points[: split + 1], points[split:]]
    if legs == 2:
        # The shared via vertex appears twice, so indexes after it shift by one.
        for entry in progress:
            if entry["pointIndex"] > split:
                entry["pointIndex"] += 1
    summary = {
        "lengthInMeters": round(length_m if length_m is not None else miles[-1] * METERS_PER_MILE),
        "travelTimeInSeconds": round(duration_s),
        "trafficDelayInSeconds": 0,
        "trafficLengthInMeters": 0,
        "departureTime": "2026-12-08T08:00:00-06:00",
        "arrivalTime": "2026-12-08T20:00:00-06:00",
    }
    return {
        "summary": summary,
        "legs": [{"summary": summary, "points": lp} for lp in leg_points],
        "sections": [
            *(
                {
                    "startPointIndex": start,
                    "endPointIndex": end,
                    "sectionType": "COUNTRY",
                    "countryCode": code,
                }
                for code, start, end in (countries or (("USA", 0, n - 1 + (legs == 2)),))
            ),
            *(
                {
                    "startPointIndex": start,
                    "endPointIndex": end,
                    "sectionType": "IMPORTANT_ROAD_STRETCH",
                    "importantRoadStretchIndex": 1,
                    "roadNumbers": [{"text": number}],
                }
                for number, start, end in roads
            ),
        ],
        "progress": progress,
    }


def body(*routes: dict[str, Any]) -> dict[str, Any]:
    return {"formatVersion": "0.0.12", "routes": list(routes)}


# Three distinct routes: straight, and two that leave it for the middle 60% of the trip.
STRAIGHT = path()
EAST = path(detours=((100.0, 400.0, 25.0),))
WEST = path(detours=((100.0, 400.0, -25.0),))
FAST_S = 30_000.0
