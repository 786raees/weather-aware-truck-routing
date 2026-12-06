import math
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import pytest
import respx
from pytest_django.fixtures import Settings

from tests.clients.tomtom_data import (
    BASE_URL,
    EAST,
    FAST_S,
    KEY,
    LAT0,
    LON,
    NO_ROUTE_BODY,
    STRAIGHT,
    URL_PATTERN,
    WEST,
    body,
    detour,
    path,
    route,
)
from tests.domain.routes import MILES_PER_DEGREE_LAT
from truckwx.clients import tomtom as tomtom_client
from truckwx.clients.errors import NoRouteFound, UpstreamTimeout
from truckwx.clients.tomtom import RouteCandidate
from truckwx.domain.geometry import cumulative_miles, haversine_mi
from truckwx.services import routes
from truckwx.services.deadline import Deadline

ORIGIN = STRAIGHT[0]
DESTINATION = STRAIGHT[-1]
MIDPOINT = (LON, (ORIGIN[1] + DESTINATION[1]) / 2)
Answer = dict[str, Any] | httpx.Response | Exception


@pytest.fixture(autouse=True)
def _key(settings: Settings) -> None:
    settings.TOMTOM_API_KEY = KEY
    settings.TOMTOM_BASE_URL = BASE_URL


class FakeTomTom:
    """Answers each TomTom call by what it asks for, whatever order parallel calls arrive in.

    The trip runs due north, so a via-point west of it is the left side. A via-point less
    than 100 mi out is the first try (60 mi on this 500 mi trip), further out the retry
    (125 mi). A call with no answer set fails the test.
    """

    def __init__(self, main: Answer, **vias: Answer) -> None:
        self.main, self.vias = main, vias
        self.asked: list[str] = []
        self.requests: dict[str, httpx.Request] = {}
        self.before: Callable[[str], object] = lambda name: None  # runs as each call arrives

    def __call__(self, request: httpx.Request) -> httpx.Response:
        locations = request.url.path.split("/")[4].split(":")
        if len(locations) == 2:
            name = "main"
        else:
            lat, lon = map(float, locations[1].split(","))
            side = "left" if lon < LON else "right"
            name = side if haversine_mi(MIDPOINT, (lon, lat)) < 100 else f"{side}_retry"
        self.asked.append(name)
        self.requests[name] = request
        self.before(name)
        answer = self.main if name == "main" else self.vias[name]
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)


@pytest.fixture
def tomtom(
    respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[..., FakeTomTom]]:
    """Install a FakeTomTom; every search is checked against the 5-call cap (NFR-R5).

    The cap counts TomTom calls; the shared client may retry one once (rule.md section 8).
    """
    call = respx_mock.get(url__regex=URL_PATTERN)
    SEARCH_CALLS.clear()
    calculate = tomtom_client.calculate

    def counted(*args: Any) -> Any:  # noqa: ANN401
        if SEARCH_CALLS:
            SEARCH_CALLS[-1] += 1
        return calculate(*args)

    monkeypatch.setattr(tomtom_client, "calculate", counted)

    def install(main: Answer, **vias: Answer) -> FakeTomTom:
        fake = FakeTomTom(main, **vias)
        call.mock(side_effect=fake)
        return fake

    yield install
    assert max(SEARCH_CALLS, default=0) <= 5


SEARCH_CALLS: list[int] = []  # TomTom calls made by each find() of the current test


def find() -> dict[str, Any]:
    SEARCH_CALLS.append(0)
    return routes.find_routes(ORIGIN, DESTINATION, Deadline(25, clock=lambda: 0.0))


def via(fake: FakeTomTom, name: str) -> tuple[float, float]:
    """The via-point of the named call as (lon, lat)."""
    lat, lon = map(float, fake.requests[name].url.path.split("/")[4].split(":")[1].split(","))
    return lon, lat


def ids(result: dict[str, Any]) -> list[str]:
    return [r["id"] for r in result["routes"]]


def durations(result: dict[str, Any]) -> list[float]:
    return [r["duration_s"] for r in result["routes"]]


ONE = body(route(STRAIGHT, FAST_S))
DUP = body(route(detour(0.05), FAST_S * 1.05, legs=2))  # 95% shared with STRAIGHT
EAST_VIA = body(route(EAST, FAST_S * 1.1, legs=2))
WEST_VIA = body(route(WEST, FAST_S * 1.2, legs=2))
THREE = body(route(WEST, FAST_S * 1.3), route(STRAIGHT, FAST_S), route(EAST, FAST_S * 1.1))


def test_three_distinct_routes_come_back_as_a_b_c_by_duration(tomtom: Any) -> None:  # noqa: ANN401
    roads = (("US-287 N", 0, 400), ("I-25 N", 400, 1000))
    main = body(
        route(WEST, FAST_S * 1.3),
        route(STRAIGHT, FAST_S, roads=roads),
        route(EAST, FAST_S * 1.1),
    )
    tomtom(main, left=DUP, right=DUP)

    result = find()

    assert ids(result) == ["A", "B", "C"]
    assert durations(result) == [30_000, 33_000, 39_000]
    assert result["routes"][0]["roads"] == ["US-287 N", "I-25 N"]
    assert result["routes"][0]["length_mi"] == pytest.approx(500.0, abs=0.1)
    assert result["notice"] is None


def test_route_payload_shape(tomtom: Any) -> None:  # noqa: ANN401
    tomtom(THREE, left=DUP, right=DUP)

    for r in find()["routes"]:
        assert set(r) == {"id", "roads", "length_mi", "duration_s", "coordinates", "cum_s"}
        assert len(r["cum_s"]) == len(r["coordinates"])
        assert all(a <= b for a, b in zip(r["cum_s"], r["cum_s"][1:], strict=False))
        assert r["cum_s"][0] == 0
        assert r["cum_s"][-1] == r["duration_s"]
        for lon, lat in r["coordinates"]:
            assert round(lon, 5) == lon
            assert round(lat, 5) == lat
            assert -101 < lon < -99 and 32 < lat < 41  # [lon, lat], not [lat, lon]


def test_main_call_and_both_via_tries_are_in_flight_together(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(ONE, left=EAST_VIA, right=WEST_VIA)
    # Each call is answered only once all three have arrived: one after another would fail.
    together = threading.Barrier(3, timeout=5)
    fake.before = lambda name: together.wait()

    assert len(find()["routes"]) == 3
    assert sorted(fake.asked) == ["left", "main", "right"]


def test_one_route_then_two_distinct_via_routes_gives_three(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(ONE, left=EAST_VIA, right=WEST_VIA)

    result = find()

    assert sorted(fake.asked) == ["left", "main", "right"]
    assert len(result["routes"]) == 3
    assert result["notice"] is None
    for name in ("left", "right"):
        assert fake.requests[name].url.params["maxAlternatives"] == "0"
    assert fake.requests["main"].url.params["maxAlternatives"] == "2"


def test_via_points_sit_left_and_right_of_the_midpoint(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(ONE, left=EAST_VIA, right=WEST_VIA)

    find()

    left, right = via(fake, "left"), via(fake, "right")
    for point in (left, right):
        assert point[1] == pytest.approx(MIDPOINT[1])  # due north: offsets go east-west
        assert haversine_mi(MIDPOINT, point) == pytest.approx(60, rel=1e-3)  # 12% of 500
    assert left[0] < LON < right[0]  # left is west when heading north


def test_main_routes_are_preferred_over_faster_via_routes(tomtom: Any) -> None:  # noqa: ANN401
    faster_via = body(route(path(detours=((150.0, 350.0, -40.0),)), FAST_S * 0.9, legs=2))
    tomtom(THREE, left=faster_via, right=faster_via)

    assert durations(find()) == [30_000, 33_000, 39_000]


def test_the_main_call_does_not_wait_for_unneeded_via_calls(
    tomtom: Any,  # noqa: ANN401
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executors: list[ThreadPoolExecutor] = []

    def real_executor(**kwargs: Any) -> ThreadPoolExecutor:  # noqa: ANN401
        executors.append(ThreadPoolExecutor(**kwargs))
        return executors[-1]

    monkeypatch.setattr(routes, "ThreadPoolExecutor", real_executor)
    fake = tomtom(THREE, left=DUP, right=DUP)
    release = threading.Event()
    fake.before = lambda name: name == "main" or release.wait(5)

    start = time.perf_counter()
    result = find()
    elapsed = time.perf_counter() - start
    release.set()
    for executor in executors:
        executor.shutdown(wait=True)

    assert len(result["routes"]) == 3
    assert elapsed < 4  # it did not sit out the via calls' 5 s


@pytest.mark.parametrize(
    ("main", "count", "message"),
    [
        (ONE, 1, "Only 1 distinct route exists between these places."),
        (
            body(route(STRAIGHT, FAST_S), route(EAST, FAST_S)),
            2,
            "Only 2 distinct routes exist between these places.",
        ),
    ],
)
def test_via_routes_that_overlap_give_fewer_routes_never_a_duplicate(
    tomtom: Any,  # noqa: ANN401
    main: dict[str, Any],
    count: int,
    message: str,
) -> None:
    fake = tomtom(main, left=DUP, right=DUP, left_retry=DUP, right_retry=DUP)

    result = find()

    assert len(fake.asked) == 5  # main + one try per side + one wider retry per side
    assert len(result["routes"]) == count
    assert result["notice"] == {"code": "fewer_routes", "message": message}


def test_retries_go_further_out_on_each_side(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(ONE, left=DUP, right=DUP, left_retry=DUP, right_retry=DUP)

    find()

    offsets = {name: haversine_mi(MIDPOINT, via(fake, name)) for name in fake.requests}
    del offsets["main"]
    assert offsets == pytest.approx(
        {"left": 60, "right": 60, "left_retry": 125, "right_retry": 125}, rel=1e-3
    )  # 12% then 25% of 500 mi
    assert via(fake, "left_retry")[0] < via(fake, "left")[0] < LON


def test_only_the_side_that_failed_is_retried(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(ONE, left=WEST_VIA, right=DUP, right_retry=EAST_VIA)

    result = find()

    assert sorted(fake.asked) == ["left", "main", "right", "right_retry"]
    assert len(result["routes"]) == 3


def test_no_retry_once_three_routes_are_found(tomtom: Any) -> None:  # noqa: ANN401
    main = body(route(STRAIGHT, FAST_S), route(EAST, FAST_S * 1.1))
    fake = tomtom(main, left=WEST_VIA, right=DUP)

    assert len(find()["routes"]) == 3
    assert sorted(fake.asked) == ["left", "main", "right"]


def test_a_via_point_without_a_route_counts_as_a_failed_try(tomtom: Any) -> None:  # noqa: ANN401
    no_route = httpx.Response(400, json=NO_ROUTE_BODY)
    fake = tomtom(ONE, left=no_route, right=EAST_VIA, left_retry=WEST_VIA)

    result = find()

    assert sorted(fake.asked) == ["left", "left_retry", "main", "right"]
    assert len(result["routes"]) == 3


def test_a_via_route_through_mexico_counts_as_a_failed_try(tomtom: Any) -> None:  # noqa: ANN401
    through_mexico = body(
        route(WEST, FAST_S * 1.2, legs=2, countries=(("USA", 0, 200), ("MEX", 200, 1002)))
    )
    fake = tomtom(ONE, left=through_mexico, right=EAST_VIA, left_retry=WEST_VIA)

    result = find()

    assert sorted(fake.asked) == ["left", "left_retry", "main", "right"]
    assert len(result["routes"]) == 3


def test_no_route_for_the_trip_itself_is_raised(tomtom: Any) -> None:  # noqa: ANN401
    no_route = httpx.Response(400, json=NO_ROUTE_BODY)
    tomtom(no_route, left=no_route, right=no_route)

    with pytest.raises(NoRouteFound):
        find()


def test_a_failed_via_call_is_ignored_when_its_route_is_not_needed(
    tomtom: Any,  # noqa: ANN401
) -> None:
    timeout = httpx.ReadTimeout("slow")
    tomtom(THREE, left=timeout, right=timeout)

    assert len(find()["routes"]) == 3


def test_a_failed_via_call_is_ignored_when_a_retry_fills_the_gap(
    tomtom: Any,  # noqa: ANN401
) -> None:
    fake = tomtom(ONE, left=httpx.ReadTimeout("slow"), right=EAST_VIA, left_retry=WEST_VIA)

    assert len(find()["routes"]) == 3
    assert "left_retry" in fake.asked


def test_a_side_whose_retry_answered_is_not_failing(tomtom: Any) -> None:  # noqa: ANN401
    # The left side failed once, then its retry found a route; the right side only finds
    # duplicates. Two routes really are all there is, so this is no error.
    fake = tomtom(
        ONE,
        left=httpx.Response(503),
        right=DUP,
        left_retry=WEST_VIA,
        right_retry=DUP,
    )

    result = find()

    assert sorted(set(fake.asked)) == ["left", "left_retry", "main", "right", "right_retry"]
    assert len(result["routes"]) == 2
    assert result["notice"] == {
        "code": "fewer_routes",
        "message": "Only 2 distinct routes exist between these places.",
    }


def test_a_side_whose_retry_found_no_route_is_not_failing(tomtom: Any) -> None:  # noqa: ANN401
    no_route = httpx.Response(400, json=NO_ROUTE_BODY)
    tomtom(ONE, left=httpx.ReadTimeout("slow"), right=DUP, left_retry=no_route, right_retry=DUP)

    assert len(find()["routes"]) == 1


def test_a_failed_via_call_is_raised_when_routes_are_missing(tomtom: Any) -> None:  # noqa: ANN401
    timeout = httpx.ReadTimeout("slow")
    tomtom(ONE, left=timeout, right=DUP, left_retry=timeout, right_retry=DUP)

    # Saying "only 1 distinct route exists" would be untrue: the route service failed.
    with pytest.raises(UpstreamTimeout):
        find()


def test_a_route_1_6x_slower_is_dropped_and_1_5x_is_kept(tomtom: Any) -> None:  # noqa: ANN401
    main = body(route(STRAIGHT, FAST_S), route(EAST, FAST_S * 1.5), route(WEST, FAST_S * 1.6))
    tomtom(main, left=DUP, right=DUP, left_retry=DUP, right_retry=DUP)

    assert durations(find()) == [FAST_S, FAST_S * 1.5]


@pytest.mark.parametrize(("shared", "kept"), [(0.91, 1), (0.89, 2)])
def test_routes_sharing_more_than_90_percent_are_one_route(
    tomtom: Any,  # noqa: ANN401
    shared: float,
    kept: int,
) -> None:
    main = body(route(STRAIGHT, FAST_S), route(detour(1 - shared), FAST_S * 1.01))
    tomtom(main, left=DUP, right=DUP, left_retry=DUP, right_retry=DUP)

    result = find()

    assert len(result["routes"]) == kept
    assert result["routes"][0]["duration_s"] == FAST_S  # the faster one stays


def candidate(coords: list[tuple[float, float]]) -> RouteCandidate:
    return RouteCandidate(coords, [0.0] * len(coords), 1.0, 0.0, (), cumulative_miles(coords))


def _candidate(coords: list[tuple[float, float]]) -> Any:  # noqa: ANN401
    return routes._Candidate(candidate(coords), routes.MAIN)


@pytest.mark.parametrize(("shared", "overlapping"), [(0.91, True), (0.89, False), (0.5, False)])
def test_routes_overlap_when_they_share_more_than_90_percent(
    shared: float, overlapping: bool
) -> None:
    straight, other = _candidate(STRAIGHT), _candidate(detour(1 - shared))

    assert routes.overlapping(straight, other) is overlapping
    assert routes.overlapping(other, straight) is overlapping


def test_a_route_lying_on_a_longer_one_overlaps_it() -> None:
    # Only 50% of the longer route lies on the shorter one, but all of the shorter does.
    assert routes.overlapping(_candidate(path(length_mi=1000.0)), _candidate(STRAIGHT))


def test_points_just_inside_and_outside_the_tolerance() -> None:
    one = [(LON, LAT0), (LON, LAT0 + 0.0001)]
    cos_lat = math.cos(math.radians(LAT0))
    near = [(lon + 0.099 / MILES_PER_DEGREE_LAT / cos_lat, lat) for lon, lat in one]
    far = [(lon + 0.101 / MILES_PER_DEGREE_LAT / cos_lat, lat) for lon, lat in one]

    assert routes.overlapping(_candidate(one), _candidate(near))
    assert not routes.overlapping(_candidate(one), _candidate(far))


@pytest.mark.parametrize(
    ("distance_mi", "first", "retry"),
    [
        (100, 40.0, 80.0),  # both floors: 12% is 12 mi, 25% is 25 mi
        (500, 60.0, 125.0),  # 12% and 25%
        (1_250, 150.0, 300.0),  # both ceilings, reached at the same distance
        (2_000, 150.0, 300.0),
    ],
)
def test_via_offsets_are_12_and_25_percent_with_their_own_clamps(
    distance_mi: float, first: float, retry: float
) -> None:
    destination = (LON, LAT0 + distance_mi / MILES_PER_DEGREE_LAT)

    assert routes.via_offsets_mi((LON, LAT0), destination) == pytest.approx(
        (first, retry), rel=1e-3
    )


def test_the_retry_is_at_least_twice_as_far_out_at_every_distance() -> None:
    for distance_mi in range(2, 3_000, 7):
        destination = (LON, LAT0 + distance_mi / MILES_PER_DEGREE_LAT)
        first, retry = routes.via_offsets_mi((LON, LAT0), destination)
        assert retry >= 2 * first - 1e-9, distance_mi


# Far enough south that a 1,430 mi route due north still ends inside the lower 48 (49.39 N):
# routes that leave it are dropped as abroad.
WIGGLY_LAT0 = 25.0


def wiggly_route(length_mi: float, vertices: int) -> list[tuple[float, float]]:
    """A road that bends at several scales, with metre-scale jitter, like TomTom polylines.

    Real roads meander at many scales; a single sine would make every bend equally far from
    the chord, which is RDP's quadratic worst case and nothing like a road.
    """
    coords = []
    for i in range(vertices):
        mile = length_mi * i / (vertices - 1)
        lat = WIGGLY_LAT0 + mile / MILES_PER_DEGREE_LAT
        east = (
            20 * math.sin(mile / 97)
            + 4 * math.sin(mile / 23)
            + 0.3 * math.sin(mile / 2.1)
            + 0.003 * math.sin(i * 12.9898)
        )
        coords.append((LON + east / MILES_PER_DEGREE_LAT / math.cos(math.radians(lat)), lat))
    return coords


def test_a_1000_mi_route_is_simplified_to_at_most_4000_vertices(tomtom: Any) -> None:  # noqa: ANN401
    coords = wiggly_route(1000.0, 14_000)
    # Via-point answers are duplicates, so only the 1,000 mi route is returned.
    dup = body(route(coords, 60_000, legs=2))
    tomtom(body(route(coords, 60_000)), left=dup, right=dup, left_retry=dup, right_retry=dup)

    (simplified,) = find()["routes"]

    assert 2 < len(simplified["coordinates"]) <= 4_000
    assert simplified["coordinates"][0] == [round(c, 5) for c in coords[0]]
    assert simplified["coordinates"][-1] == [round(c, 5) for c in coords[-1]]
    assert simplified["cum_s"][-1] == simplified["duration_s"] == 60_000


def _shifted(coords: list[tuple[float, float]], east_deg: float) -> list[tuple[float, float]]:
    return [(lon + east_deg, lat) for lon, lat in coords]


@pytest.mark.perf
def test_a_denver_chicago_sized_answer_is_processed_in_under_1_5_s(
    tomtom: Any,  # noqa: ANN401
) -> None:
    # Sized like TomTom's live Denver -> Chicago answer (not committable): three main routes
    # of 14,318, 12,815 and 15,447 vertices, one a near-copy of another, so a via route of
    # 10,823 vertices fills the gap. Everything but the network is timed: JSON decoding,
    # parsing, overlap checks, simplification and the response body.
    fastest = wiggly_route(1015.0, 14_318)
    main = body(
        route(fastest, 50_000),
        route(_shifted(wiggly_route(1197.0, 12_815), 0.6), 62_000),
        route(_shifted(wiggly_route(1430.0, 15_447), 0.0005), 71_000),  # ~0.03 mi off: a copy
    )
    left = body(route(_shifted(wiggly_route(1100.0, 10_823), -0.6), 58_000, legs=2))
    right = body(route(fastest, 50_500, legs=2))
    tomtom(main, left=left, right=right, right_retry=right)

    # Best of 10 runs, as for route sampling (STORY-05): load only ever slows a run, while a
    # regression slows every run. Measured: about 0.3 s on CI; on the dev laptop the best of
    # 10 was 0.95-1.20 s idle and 0.99-1.07 s beside two full test runs, while single runs
    # reached 2.2 s (so a median failed). 1.5 s is 5x the CI time and 1.25x the slowest best
    # seen locally: a busy laptop passes, a 5x slowdown on CI fails, and our processing stays
    # under half of the 3 s NFR-P3 budget.
    runs = []
    for _ in range(10):
        start = time.perf_counter()
        assert len(find()["routes"]) == 3
        runs.append(time.perf_counter() - start)
    assert min(runs) < 1.5
