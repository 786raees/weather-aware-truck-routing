"""Up to three distinct, reasonable truck routes labelled A/B/C (FR-06, ARCHITECTURE §2.4).

Candidates slower than 1.5x the fastest, or sharing more than 90% of their length with a
kept route, are dropped. TomTom takes 2.3-6.6 s to compute alternatives but about 1 s for
one route, so the search runs on a time budget (ADR-13). Four calls start at once: the best
route alone (route A), the best route with two alternatives, and a via-point route left and
right of the midpoint. Alternatives back within the 2.7 s budget are preferred, topped up
from the via routes; otherwise the answer at the budget is A plus the distinct via routes
already back. With fewer than 2 routes then, the calls in flight are waited for until there
are 2, the alternatives answer, or the 4.5 s cap. The cap ends every search: with no main
route by then the via routes back are the answer. A search fails only when no route was
kept: a routing timeout while a main call is still out, else route A's own error. At most
5 TomTom HTTP requests go out per search, retries included, none after the answer. Late
answers are dropped, not prepared and not waited for. Nothing here is cached (ADR-04).
"""

import math
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from functools import cached_property
from threading import Event, Semaphore
from time import monotonic
from typing import Any, Final

from truckwx.clients import tomtom
from truckwx.clients.errors import NoRouteFound, UpstreamError, UpstreamTimeout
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
# Server time for a search (NFR-P3 is 3 s): what is back by then is the answer. About 0.3 s
# is left for our own processing and the response.
ROUTES_BUDGET_S: Final = 2.7
# One route is no comparison: with fewer than MIN_ROUTES at the budget, calls still in flight
# are waited for until there are, the alternatives answer, or this cap is reached. The cap is
# also the hard limit for the whole search: whatever is back by then is the answer.
MIN_ROUTES: Final = 2
ROUTES_GRACE_CAP_S: Final = 4.5
# TomTom HTTP requests per search, the shared client's retries included (NFR-R5). The first
# four calls leave one spare: route A's transport retry or one via-point retry, not both.
MAX_CALLS: Final = 5
FIRST_CALLS: Final = 4  # route A, alternatives, and one via-point per side
# Via-point offset from the midpoint, as a share of the origin-destination distance, clamped.
# 20% gave the most usable via routes on the eight reference and border trips (6-25% tried,
# ADR-13).
VIA_SHARE: Final = 0.20
VIA_MIN_MI: Final = 40.0
VIA_MAX_MI: Final = 200.0
# The retry's clamps are twice the first try's floor and 1.5x its ceiling, so the retry is
# always further out, never the same call again. At 300 mi off the midpoint of a 1,500 mi
# trip the detour adds about 8%, well inside the 1.5x rule.
VIA_RETRY_SHARE: Final = 0.25
VIA_RETRY_MIN_MI: Final = 80.0
VIA_RETRY_MAX_MI: Final = 300.0
SIDES: Final = (1, -1)  # left, then right, of the origin-destination line
# Tiers order the candidates: the main calls' routes are preferred, then first via tries.
MAIN, VIA, RETRY = 0, 1, 2
SIMPLIFY_TOLERANCE_MI: Final = 30 / METERS_PER_MILE  # 30 m keeps road shape at map zooms
COORD_DECIMALS: Final = 5  # about 1 m
MILES_PER_DEGREE_LAT: Final = EARTH_RADIUS_MI * math.pi / 180
ATTRIBUTION: Final = "Routing © TomTom"


@dataclass(eq=False)
class _Candidate:
    """A TomTom route, where it came from, its 0.1 mi samples for overlap checks and its
    simplified line. `_ready` builds them in the worker thread that fetched the route,
    while the request waits on the network, so the answer at the budget only compares.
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

    @cached_property
    def simplified(self) -> tuple[list[LonLat], list[float]]:
        return simplify(self.route.coords, self.route.cum_s, SIMPLIFY_TOLERANCE_MI)


def _ready(routes: list[RouteCandidate], tier: int, answered: Event) -> list[_Candidate]:
    """Candidates with their samples and line built, or none once the search has answered:
    a late answer is dropped, so preparing it would only spend CPU."""
    if answered.is_set():
        return []
    candidates = [_Candidate(route, tier) for route in routes]
    for candidate in candidates:
        _ = candidate.cells, candidate.simplified
    return candidates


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
    fastest = min((c.route.duration_s for c in pool), default=0.0)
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
    origin: LonLat,
    destination: LonLat,
    offset_mi: float,
    side: int,
    tier: int,
    answered: Event,
    deadline: Deadline,
) -> _Candidate | None:
    """The one route through the via-point; None when there is none (off-road, water) or the
    search has already answered."""
    via = via_point(origin, destination, offset_mi, side)
    try:
        # Speculative: a failed via call is retried further out, never sent again as is.
        found = tomtom.calculate([origin, via, destination], 0, deadline, may_retry=None)
        return next(iter(_ready(found[:1], tier, answered)), None)
    except NoRouteFound:
        return None


def _main_call(
    waypoints: list[LonLat],
    max_alternatives: int,
    may_retry: Callable[[], bool] | None,
    answered: Event,
    deadline: Deadline,
) -> list[_Candidate]:
    found = tomtom.calculate(waypoints, max_alternatives, deadline, may_retry=may_retry)
    return _ready(found, MAIN, answered)


def _payload(label: str, candidate: _Candidate) -> dict[str, Any]:
    route = candidate.route
    coords, cum_s = candidate.simplified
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


def _notice(count: int, complete: bool) -> dict[str, str] | None:
    """None for 3 routes. "Only N exist" only when every call answered (`complete`): a call
    still in flight, dropped at the budget or the cap, or failed may have held another."""
    if count == MAX_ROUTES:
        return None
    if complete:
        routes = "1 distinct route exists" if count == 1 else f"{count} distinct routes exist"
        return {"code": "fewer_routes", "message": f"Only {routes} between these places."}
    routes = "the 1 route" if count == 1 else f"the {count} routes"
    return {
        "code": "fewer_routes_in_time",
        "message": f"Showing {routes} found in time; more may exist.",
    }


def _take(
    open_calls: dict[Future[_Candidate | None], int],
    pool: list[_Candidate],
    errors: dict[int, Exception],
) -> dict[int, _Candidate | None]:
    """Move the via-point calls that are back out of `open_calls`, their routes into `pool`.

    Returns what each of those sides found. `errors` keeps each side's latest failure: a
    side whose later try answered (with a route or an honest "no route") is no longer
    failing.
    """
    found: dict[int, _Candidate | None] = {}
    for call in [call for call in open_calls if call.done()]:
        side = open_calls.pop(call)
        try:
            found[side] = call.result()
            errors.pop(side, None)
        except (UpstreamError, SearchDeadlineExceeded) as exc:
            errors[side] = exc
            found[side] = None
        if (candidate := found[side]) is not None:
            pool.append(candidate)
    return found


def _left(until: float) -> float:
    return max(0.0, until - monotonic())


def _succeeded(call: Future[Any]) -> bool:
    return call.done() and call.exception() is None


def _main_routes(
    fast: Future[list[_Candidate]],
    alts: Future[list[_Candidate]],
    budget_end: float,
    grace_end: float,
) -> Future[list[_Candidate]] | None:
    """The alternatives call if back within the budget, else route A's call.

    With neither back by the budget, whichever main call answers first is used, up to the
    grace cap. None when both failed, or neither answered by the cap. A `NoRouteFound` from
    either is raised at once: the trip itself has no drivable route.
    """
    while True:
        for call in (fast, alts):
            if call.done() and isinstance(error := call.exception(), NoRouteFound):
                raise error
        if _succeeded(alts):
            return alts
        if _succeeded(fast) and (alts.done() or _left(budget_end) <= 0):
            return fast
        pending = [call for call in (fast, alts) if not call.done()]
        if not pending or _left(grace_end) <= 0:
            return None
        # Before the budget the alternatives are waited for; after it, either main call.
        until = budget_end if _left(budget_end) > 0 else grace_end
        wait(pending, timeout=_left(until), return_when=FIRST_COMPLETED)


def find_routes(origin: LonLat, destination: LonLat, deadline: Deadline) -> dict[str, Any]:
    """The `/routes` body: routes A, B, C by ascending duration, plus a notice when < 3.

    Any route kept is an answer: a call that failed, was cut off or is still out only
    turns the notice into "found in time". With no route kept it raises: `NoRouteFound`
    when a main call found none (at once), `UpstreamTimeout` when a main call is still out
    at the 4.5 s cap, else route A's own error (`clients/errors.py`, or
    `SearchDeadlineExceeded`).
    """
    started = monotonic()
    budget_end = started + ROUTES_BUDGET_S
    grace_end = started + ROUTES_GRACE_CAP_S
    first_mi, retry_mi = via_offsets_mi(origin, destination)
    # All first calls in flight together; the shared httpx client is thread-safe and every
    # call is deadline-capped.
    executor = ThreadPoolExecutor(max_workers=MAX_CALLS)
    spare = Semaphore(MAX_CALLS - FIRST_CALLS)
    answered = Event()  # set once the search has its answer; late calls skip preparing

    def take_spare() -> bool:
        # Asked by route A's client after its backoff, right before the retry would go out,
        # so nothing goes out once the search has answered (its answer would be dropped).
        # The via retry is only considered once route A's call is done (`settled` needs
        # fast.done()), so it never takes the spare while route A's retry is waiting on it.
        return not answered.is_set() and spare.acquire(blocking=False)

    try:
        # Only route A may use the client's retry, and only while the spare request is left.
        fast = executor.submit(
            _main_call, [origin, destination], 0, take_spare, answered, deadline
        )
        alts = executor.submit(
            _main_call,
            [origin, destination],
            tomtom.MAX_ALTERNATIVES,
            None,
            answered,
            deadline,
        )
        # Via-point calls whose answer is not taken yet, with their side.
        open_vias = {
            executor.submit(
                _via_route, origin, destination, first_mi, side, VIA, answered, deadline
            ): side
            for side in SIDES
        }
        main = _main_routes(fast, alts, budget_end, grace_end)
        # With no main route by the grace cap, the via routes already back are the answer.
        pool = list(main.result()) if main else []
        memo: dict[tuple[int, int], bool] = {}
        kept = select(pool, memo)
        errors: dict[int, Exception] = {}
        if len(kept) < MAX_ROUTES:
            wait(open_vias, timeout=_left(budget_end))
            found = _take(open_vias, pool, errors)
            kept = select(pool, memo)
            # A side whose try errored is retried before one that only found a duplicate.
            failed = sorted(
                (side for side in found if found[side] not in kept),
                key=lambda side: side not in errors,
            )
            # A retry is the same kind of call as the first round, which took `elapsed`;
            # it only runs if it can be back within the budget, for one side, on the spare
            # request route A's retry did not take.
            elapsed = monotonic() - started
            settled = fast.done() and alts.done() and not open_vias
            if (
                len(kept) < MAX_ROUTES
                and failed
                and settled
                and _left(budget_end) >= elapsed
                and take_spare()
            ):
                side = failed[0]
                retry = executor.submit(
                    _via_route, origin, destination, retry_mi, side, RETRY, answered, deadline
                )
                open_vias[retry] = side
                wait(open_vias, timeout=_left(budget_end))
                _take(open_vias, pool, errors)
                kept = select(pool, memo)
        # Grace: fewer than 2 routes is no comparison, so wait on for the calls in flight
        # until there are 2, the alternatives answer, or the grace cap.
        alts_used = main is alts
        while len(kept) < MIN_ROUTES:
            if not alts_used and _succeeded(alts):
                alts_used = True
                pool.extend(alts.result())
                _take(open_vias, pool, errors)
                kept = select(pool, memo)
                break
            in_flight = [*open_vias, *([] if alts.done() else [alts])]
            if not in_flight or _left(grace_end) <= 0:
                break
            wait(in_flight, timeout=_left(grace_end), return_when=FIRST_COMPLETED)
            _take(open_vias, pool, errors)
            kept = select(pool, memo)
        if not kept:
            if not (fast.done() and alts.done()):
                raise UpstreamTimeout(tomtom.UPSTREAM, "no route came back by the grace cap")
            fast.result()  # both main calls failed: raise route A's error
    finally:
        # Late calls are left to finish on their own and their answers dropped.
        answered.set()
        executor.shutdown(wait=False, cancel_futures=True)
    return {
        "routes": [_payload(label, c) for label, c in zip(LABELS, kept, strict=False)],
        # Every call answered: the alternatives were used, no via call is still out and no
        # side's latest try failed.
        "notice": _notice(len(kept), complete=alts_used and not open_vias and not errors),
    }
