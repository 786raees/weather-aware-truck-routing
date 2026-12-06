"""Up to three distinct, reasonable truck routes labelled A/B/C (FR-06, ARCHITECTURE §2.4).

One TomTom call asks for the best route plus two alternatives. Candidates slower than 1.5x
the fastest, or sharing more than 90% of their length with a kept route, are dropped. While
fewer than three remain, via-points left and right of the origin-destination midpoint force
new candidates: one call per side, then one wider retry per side, so at most five TomTom
calls per search (NFR-R5). Nothing here is cached (ADR-04).
"""

import math
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Final

from truckwx.clients import tomtom
from truckwx.clients.errors import NoRouteFound
from truckwx.clients.tomtom import RouteCandidate
from truckwx.domain.geometry import (
    EARTH_RADIUS_MI,
    LonLat,
    cumulative_miles,
    haversine_mi,
    point_at_mile,
    simplify,
)
from truckwx.domain.units import METERS_PER_MILE
from truckwx.services.deadline import Deadline

MAX_ROUTES: Final = 3
LABELS: Final = "ABC"
MAX_DURATION_RATIO: Final = 1.5  # "reasonable": no slower than 1.5x the fastest (FR-06)
MAX_OVERLAP_SHARE: Final = 0.9  # "distinct": no more than 90% of the length shared (FR-06)
OVERLAP_TOLERANCE_MI: Final = 0.1  # a point within this of the other route is shared
OVERLAP_STEP_MI: Final = 0.1  # routes are compared at points this far apart
# Via-point offset from the midpoint, as a share of the origin-destination distance.
VIA_SHARE: Final = 0.12
VIA_MIN_MI: Final = 40.0
VIA_MAX_MI: Final = 150.0
# The retry per side moves the via-point out by 25 : 12, so it is further out than the first
# try at every distance, including where the 40-150 mi clamp applied.
VIA_RETRY_SHARE: Final = 0.25
SIMPLIFY_TOLERANCE_MI: Final = 30 / METERS_PER_MILE  # 30 m keeps road shape at map zooms
COORD_DECIMALS: Final = 5  # about 1 m
MILES_PER_DEGREE_LAT: Final = EARTH_RADIUS_MI * math.pi / 180
ATTRIBUTION: Final = "Routing © TomTom"


@dataclass(eq=False)
class _Candidate:
    """A TomTom route plus its 0.1 mi samples, bucketed for fast "is it near" lookups."""

    route: RouteCandidate
    samples: list[LonLat] = field(init=False)
    cells: dict[tuple[int, int], list[LonLat]] = field(init=False)

    def __post_init__(self) -> None:
        coords = self.route.coords
        miles = cumulative_miles(coords)
        steps = int(miles[-1] / OVERLAP_STEP_MI)
        self.samples = [point_at_mile(coords, miles, i * OVERLAP_STEP_MI) for i in range(steps)]
        self.samples.append(coords[-1])
        self.cells = {}
        for point in self.samples:
            self.cells.setdefault(_cell(point), []).append(point)


# Grid cells are at least OVERLAP_TOLERANCE_MI wide up to this latitude, so every point
# within the tolerance lies in the 3 x 3 cells around a sample. Lower-48 routes stay far
# below it.
_CELL_MAX_LAT: Final = 60.0
_CELL_LAT_DEG: Final = OVERLAP_TOLERANCE_MI / MILES_PER_DEGREE_LAT
_CELL_LON_DEG: Final = _CELL_LAT_DEG / math.cos(math.radians(_CELL_MAX_LAT))
_NEAR_LIMIT_SQ: Final = _CELL_LAT_DEG**2  # the tolerance, squared, in degrees of latitude


def _cell(point: LonLat) -> tuple[int, int]:
    return math.floor(point[0] / _CELL_LON_DEG), math.floor(point[1] / _CELL_LAT_DEG)


def _near(point: LonLat, other: _Candidate) -> bool:
    lon, lat = point
    cos_lat = math.cos(math.radians(lat))
    cx, cy = _cell(point)
    for x in (cx - 1, cx, cx + 1):
        for y in (cy - 1, cy, cy + 1):
            for olon, olat in other.cells.get((x, y), ()):
                # Equirectangular at this latitude: exact enough over 0.1 mi.
                if ((olon - lon) * cos_lat) ** 2 + (olat - lat) ** 2 <= _NEAR_LIMIT_SQ:
                    return True
    return False


def _mostly_near(x: _Candidate, y: _Candidate) -> bool:
    """More than 90% of x's length lies near y. Stops as soon as that is ruled out."""
    total = len(x.samples)
    # share = (total - misses) / total > MAX_OVERLAP_SHARE  <=>  misses < misses_allowed
    misses_allowed = total - MAX_OVERLAP_SHARE * total
    misses = 0
    for point in x.samples:
        if not _near(point, y):
            misses += 1
            if misses >= misses_allowed:
                return False
    return True


def overlapping(a: _Candidate, b: _Candidate) -> bool:
    """The two share more than 90% of the length of either one, so they are not distinct.

    Either way round: a short route lying wholly on a longer one is not distinct from it.
    """
    return _mostly_near(a, b) or _mostly_near(b, a)


def select(pool: list[_Candidate], memo: dict[tuple[int, int], bool]) -> list[_Candidate]:
    """The fastest candidates that are reasonable and distinct from each other, at most 3.

    `memo` keeps pair results across calls, as the pool grows by one via route at a time.
    """
    fastest = min(c.route.duration_s for c in pool)
    kept: list[_Candidate] = []
    for candidate in sorted(pool, key=lambda c: c.route.duration_s):
        if len(kept) == MAX_ROUTES or candidate.route.duration_s > MAX_DURATION_RATIO * fastest:
            break
        if not any(_overlapping(candidate, k, memo) for k in kept):
            kept.append(candidate)
    return kept


def _overlapping(a: _Candidate, b: _Candidate, memo: dict[tuple[int, int], bool]) -> bool:
    key = (min(id(a), id(b)), max(id(a), id(b)))
    if key not in memo:
        memo[key] = overlapping(a, b)
    return memo[key]


def via_point(origin: LonLat, destination: LonLat, offset_mi: float, side: int) -> LonLat:
    """The point `offset_mi` from the midpoint, perpendicular to the line; side +1 is left."""
    mid_lon, mid_lat = (origin[0] + destination[0]) / 2, (origin[1] + destination[1]) / 2
    cos_lat = math.cos(math.radians(mid_lat))
    # Local frame in degrees of latitude, so both axes have the same scale.
    dx, dy = (destination[0] - origin[0]) * cos_lat, destination[1] - origin[1]
    norm = math.hypot(dx, dy)
    offset_deg = side * offset_mi / MILES_PER_DEGREE_LAT
    return mid_lon - offset_deg * dy / norm / cos_lat, mid_lat + offset_deg * dx / norm


def via_offsets_mi(origin: LonLat, destination: LonLat) -> tuple[float, float]:
    """The first and retry via-point offsets for this trip."""
    first = min(VIA_MAX_MI, max(VIA_MIN_MI, VIA_SHARE * haversine_mi(origin, destination)))
    return first, first * VIA_RETRY_SHARE / VIA_SHARE


def _via_tries(origin: LonLat, destination: LonLat) -> Iterator[tuple[int, LonLat]]:
    for offset in via_offsets_mi(origin, destination):
        for side in (1, -1):
            yield side, via_point(origin, destination, offset, side)


def _payload(label: str, route: RouteCandidate) -> dict[str, Any]:
    coords, cum_s = simplify(route.coords, route.cum_s, SIMPLIFY_TOLERANCE_MI)
    return {
        "id": label,
        "roads": list(route.roads),
        "length_mi": round(route.length_mi, 1),
        "duration_s": round(route.duration_s),
        "coordinates": [
            [round(lon, COORD_DECIMALS), round(lat, COORD_DECIMALS)] for lon, lat in coords
        ],
        # Rounding is monotonic, so the profile stays non-decreasing and ends at duration_s.
        "cum_s": [round(s) for s in cum_s],
    }


def _notice(count: int) -> dict[str, str] | None:
    if count == MAX_ROUTES:
        return None
    routes = "1 distinct route exists" if count == 1 else f"{count} distinct routes exist"
    return {"code": "fewer_routes", "message": f"Only {routes} between these places."}


def find_routes(origin: LonLat, destination: LonLat, deadline: Deadline) -> dict[str, Any]:
    """The `/routes` body: routes A, B, C by ascending duration, plus a notice when < 3.

    Raises `NoRouteFound` when TomTom finds none, the other typed errors from
    `clients/errors.py`, or `SearchDeadlineExceeded`.
    """
    first = tomtom.calculate([origin, destination], tomtom.MAX_ALTERNATIVES, deadline)
    pool = [_Candidate(route) for route in first]
    memo: dict[tuple[int, int], bool] = {}
    kept = select(pool, memo)
    succeeded: set[int] = set()
    for side, via in _via_tries(origin, destination):
        if len(kept) == MAX_ROUTES:
            break
        if side in succeeded:  # the retry is only for a side whose first try was dropped
            continue
        try:
            routes = tomtom.calculate([origin, via, destination], 0, deadline)
        except NoRouteFound:  # a via-point off the road network or across water
            continue
        candidate = _Candidate(routes[0])
        pool.append(candidate)
        kept = select(pool, memo)
        if candidate in kept:
            succeeded.add(side)
    return {
        "routes": [_payload(label, c.route) for label, c in zip(LABELS, kept, strict=False)],
        "notice": _notice(len(kept)),
    }
