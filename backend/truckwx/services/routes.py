"""Up to three distinct, reasonable truck routes labelled A/B/C (FR-06, ARCHITECTURE §2.4).

Candidates slower than 1.5x the fastest, or sharing more than 90% of their length with a
kept route, are dropped. TomTom takes about 2.5 s to compute alternatives and a via-point
route takes about 1 s, so the search is speculative (ADR-13): the main call (best route plus
two alternatives) and the two via-point calls left and right of the midpoint start at once.
The main call's routes come first; via-point routes only fill a gap, and are not waited for
when the main call already gave three. A side whose via route was dropped is retried once,
further out, both sides in parallel: at most five TomTom calls per search (NFR-R5). Nothing
here is cached (ADR-04).
"""

import math
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from functools import cached_property
from typing import Any, Final

from truckwx.clients import tomtom
from truckwx.clients.errors import NoRouteFound, UpstreamError
from truckwx.clients.tomtom import RouteCandidate
from truckwx.domain.geometry import EARTH_RADIUS_MI, LonLat, haversine_mi, simplify
from truckwx.domain.units import METERS_PER_MILE
from truckwx.services.deadline import Deadline, SearchDeadlineExceeded

MAX_ROUTES: Final = 3
LABELS: Final = "ABC"
MAX_DURATION_RATIO: Final = 1.5  # "reasonable": no slower than 1.5x the fastest (FR-06)
MAX_OVERLAP_SHARE: Final = 0.9  # "distinct": no more than 90% of the length shared (FR-06)
OVERLAP_TOLERANCE_MI: Final = 0.1  # a point within this of the other route is shared
OVERLAP_STEP_MI: Final = 0.1  # routes are compared at points this far apart
# Via-point offset from the midpoint, as a share of the origin-destination distance, clamped.
VIA_SHARE: Final = 0.12
VIA_MIN_MI: Final = 40.0
VIA_MAX_MI: Final = 150.0
# The retry's clamp is twice the first try's, so the retry is always at least twice as far
# out, never the same call again. At 300 mi off the midpoint of a 1,500 mi trip the detour
# adds about 8%, well inside the 1.5x rule.
VIA_RETRY_SHARE: Final = 0.25
VIA_RETRY_MIN_MI: Final = 80.0
VIA_RETRY_MAX_MI: Final = 300.0
SIDES: Final = (1, -1)  # left, then right, of the origin-destination line
# Tiers order the candidates: the main call's routes are preferred, then first via tries.
MAIN, VIA, RETRY = 0, 1, 2
SIMPLIFY_TOLERANCE_MI: Final = 30 / METERS_PER_MILE  # 30 m keeps road shape at map zooms
COORD_DECIMALS: Final = 5  # about 1 m
MILES_PER_DEGREE_LAT: Final = EARTH_RADIUS_MI * math.pi / 180
ATTRIBUTION: Final = "Routing © TomTom"


@dataclass(eq=False)
class _Candidate:
    """A TomTom route, where it came from, and its 0.1 mi samples for overlap checks.

    The samples are built on first use: a route that is never compared costs nothing.
    """

    route: RouteCandidate
    tier: int

    @cached_property
    def samples(self) -> list[LonLat]:
        coords, miles = self.route.coords, self.route.miles
        samples = []
        i = 0
        # One walk along the line: the vertex index only moves forward.
        for k in range(int(miles[-1] / OVERLAP_STEP_MI)):
            mile = k * OVERLAP_STEP_MI
            while miles[i + 1] < mile:
                i += 1
            span = miles[i + 1] - miles[i]
            f = (mile - miles[i]) / span if span else 0.0
            (lon0, lat0), (lon1, lat1) = coords[i], coords[i + 1]
            samples.append((lon0 + f * (lon1 - lon0), lat0 + f * (lat1 - lat0)))
        samples.append(coords[-1])
        return samples

    @cached_property
    def cells(self) -> dict[tuple[int, int], list[LonLat]]:
        cells: dict[tuple[int, int], list[LonLat]] = {}
        for point in self.samples:
            cells.setdefault(_cell(point), []).append(point)
        return cells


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
    """Up to 3 reasonable candidates, distinct from each other, by tier then duration.

    `memo` keeps pair results across calls, as via-point routes join the pool.
    """
    fastest = min(c.route.duration_s for c in pool)
    kept: list[_Candidate] = []
    for candidate in sorted(pool, key=lambda c: (c.tier, c.route.duration_s)):
        if len(kept) == MAX_ROUTES:
            break
        if candidate.route.duration_s <= MAX_DURATION_RATIO * fastest and not any(
            _overlapping(candidate, k, memo) for k in kept
        ):
            kept.append(candidate)
    return sorted(kept, key=lambda c: c.route.duration_s)  # labels A, B, C by travel time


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
    """The first and retry via-point offsets for this trip, each clamped."""
    distance = haversine_mi(origin, destination)
    return (
        min(VIA_MAX_MI, max(VIA_MIN_MI, VIA_SHARE * distance)),
        min(VIA_RETRY_MAX_MI, max(VIA_RETRY_MIN_MI, VIA_RETRY_SHARE * distance)),
    )


def _via_route(
    origin: LonLat, destination: LonLat, offset_mi: float, side: int, deadline: Deadline
) -> RouteCandidate | None:
    """The one route through the via-point, or None when there is none (off-road, water)."""
    via = via_point(origin, destination, offset_mi, side)
    try:
        return tomtom.calculate([origin, via, destination], 0, deadline)[0]
    except NoRouteFound:
        return None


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


def _gather(
    futures: dict[int, Future[RouteCandidate | None]],
    tier: int,
    pool: list[_Candidate],
    errors: dict[int, Exception],
) -> dict[int, _Candidate | None]:
    """Wait for one via-point call per side; add each route found to `pool`.

    `errors` keeps each side's latest failure: a side whose later try answered (with a
    route or an honest "no route") is no longer failing.
    """
    found: dict[int, _Candidate | None] = {}
    for side, future in futures.items():
        try:
            route = future.result()
            errors.pop(side, None)
        except (UpstreamError, SearchDeadlineExceeded) as exc:
            errors[side] = exc
            route = None
        found[side] = None if route is None else _Candidate(route, tier)
        if (candidate := found[side]) is not None:
            pool.append(candidate)
    return found


def find_routes(origin: LonLat, destination: LonLat, deadline: Deadline) -> dict[str, Any]:
    """The `/routes` body: routes A, B, C by ascending duration, plus a notice when < 3.

    Raises `NoRouteFound` when TomTom finds none, the other typed errors from
    `clients/errors.py`, or `SearchDeadlineExceeded`. A via-point call that fails is only
    an error when its route was needed: then the honest answer is the failure, not "only N
    routes exist".
    """
    first_mi, retry_mi = via_offsets_mi(origin, destination)
    # Three threads per request, so the main call and both first via tries are in flight
    # together; the shared httpx client is thread-safe and every call is deadline-capped.
    executor = ThreadPoolExecutor(max_workers=1 + len(SIDES))
    try:
        main = executor.submit(
            tomtom.calculate, [origin, destination], tomtom.MAX_ALTERNATIVES, deadline
        )
        vias = {
            side: executor.submit(_via_route, origin, destination, first_mi, side, deadline)
            for side in SIDES
        }
        pool = [_Candidate(route, MAIN) for route in main.result()]
        memo: dict[tuple[int, int], bool] = {}
        kept = select(pool, memo)
        errors: dict[int, Exception] = {}
        if len(kept) < MAX_ROUTES:
            found = _gather(vias, VIA, pool, errors)
            kept = select(pool, memo)
            failed = [side for side in SIDES if found[side] not in kept]
            if len(kept) < MAX_ROUTES and failed:
                retries = {
                    side: executor.submit(
                        _via_route, origin, destination, retry_mi, side, deadline
                    )
                    for side in failed
                }
                _gather(retries, RETRY, pool, errors)
                kept = select(pool, memo)
        # Every side still failing was needed: a side is only retried, and kept failing,
        # while routes are missing.
        if len(kept) < MAX_ROUTES and errors:
            raise next(iter(errors.values()))
    finally:
        # Unneeded speculative calls are left to finish on their own and their results
        # dropped; nothing waits for them.
        executor.shutdown(wait=False, cancel_futures=True)
    return {
        "routes": [_payload(label, c.route) for label, c in zip(LABELS, kept, strict=False)],
        "notice": _notice(len(kept)),
    }
