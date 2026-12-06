import math
import statistics
import time
from collections.abc import Iterator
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
from truckwx.clients.errors import NoRouteFound
from truckwx.clients.tomtom import RouteCandidate
from truckwx.domain.geometry import haversine_mi
from truckwx.services import routes
from truckwx.services.deadline import Deadline

ORIGIN = STRAIGHT[0]
DESTINATION = STRAIGHT[-1]


@pytest.fixture(autouse=True)
def _key(settings: Settings) -> None:
    settings.TOMTOM_API_KEY = KEY
    settings.TOMTOM_BASE_URL = BASE_URL


@pytest.fixture
def tomtom(respx_mock: respx.MockRouter) -> Iterator[respx.Route]:
    """The TomTom endpoint; every test path is checked against the 5-call cap (NFR-R5)."""
    call = respx_mock.get(url__regex=URL_PATTERN)
    yield call
    assert call.call_count <= 5


def answers(call: respx.Route, *bodies: dict[str, Any] | httpx.Response) -> None:
    call.mock(
        side_effect=[
            b if isinstance(b, httpx.Response) else httpx.Response(200, json=b) for b in bodies
        ]
    )


def find() -> dict[str, Any]:
    return routes.find_routes(ORIGIN, DESTINATION, Deadline(25, clock=lambda: 0.0))


def locations(call: respx.Route, n: int) -> list[str]:
    return call.calls[n].request.url.path.split("/")[4].split(":")


def via(call: respx.Route, n: int) -> tuple[float, float]:
    """The via-point of call `n` as (lon, lat)."""
    lat, lon = map(float, locations(call, n)[1].split(","))
    return lon, lat


def test_three_distinct_routes_come_back_as_a_b_c_by_duration(tomtom: respx.Route) -> None:
    roads = (("US-287 N", 0, 400), ("I-25 N", 400, 1000))
    answers(
        tomtom,
        body(
            route(WEST, FAST_S * 1.3),
            route(STRAIGHT, FAST_S, roads=roads),
            route(EAST, FAST_S * 1.1),
        ),
    )

    result = find()

    assert tomtom.call_count == 1
    assert [r["id"] for r in result["routes"]] == ["A", "B", "C"]
    assert [r["duration_s"] for r in result["routes"]] == [30_000, 33_000, 39_000]
    a = result["routes"][0]
    assert a["roads"] == ["US-287 N", "I-25 N"]
    assert a["length_mi"] == pytest.approx(500.0, abs=0.1)
    assert result["notice"] is None


def test_route_payload_shape(tomtom: respx.Route) -> None:
    answers(tomtom, body(route(STRAIGHT, FAST_S), route(EAST, FAST_S), route(WEST, FAST_S)))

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


def test_one_route_then_two_distinct_via_routes_gives_three(tomtom: respx.Route) -> None:
    answers(
        tomtom,
        body(route(STRAIGHT, FAST_S)),
        body(route(EAST, FAST_S * 1.1, legs=2)),
        body(route(WEST, FAST_S * 1.2, legs=2)),
    )

    result = find()

    assert tomtom.call_count == 3
    assert len(result["routes"]) == 3
    assert result["notice"] is None
    assert len(locations(tomtom, 0)) == 2
    for n in (1, 2):
        assert len(locations(tomtom, n)) == 3
        assert tomtom.calls[n].request.url.params["maxAlternatives"] == "0"


def test_via_points_sit_left_and_right_of_the_midpoint(tomtom: respx.Route) -> None:
    answers(
        tomtom,
        body(route(STRAIGHT, FAST_S)),
        body(route(EAST, FAST_S, legs=2)),
        body(route(WEST, FAST_S, legs=2)),
    )

    find()

    mid_lat = (ORIGIN[1] + DESTINATION[1]) / 2
    left, right = via(tomtom, 1), via(tomtom, 2)
    for point in (left, right):
        assert point[1] == pytest.approx(mid_lat)  # the trip runs due north: offsets go east-west
        assert haversine_mi((LON, mid_lat), point) == pytest.approx(60, rel=1e-3)  # 12% of 500
    assert left[0] < LON < right[0]  # first left (west, heading north), then right


@pytest.mark.parametrize(
    ("first", "count", "message"),
    [
        ((STRAIGHT,), 1, "Only 1 distinct route exists between these places."),
        ((STRAIGHT, EAST), 2, "Only 2 distinct routes exist between these places."),
    ],
)
def test_via_routes_that_overlap_give_fewer_routes_never_a_duplicate(
    tomtom: respx.Route, first: tuple[list[tuple[float, float]], ...], count: int, message: str
) -> None:
    same = body(route(detour(0.05), FAST_S * 1.05, legs=2))  # 95% shared with STRAIGHT
    answers(tomtom, body(*(route(c, FAST_S) for c in first)), same, same, same, same)

    result = find()

    assert tomtom.call_count == 5  # 1 + one per side + one wider retry per side
    assert len(result["routes"]) == count
    assert result["notice"] == {"code": "fewer_routes", "message": message}


def test_retries_go_wider_on_each_side(tomtom: respx.Route) -> None:
    same = body(route(STRAIGHT, FAST_S, legs=2))
    answers(tomtom, body(route(STRAIGHT, FAST_S)), same, same, same, same)

    find()

    midpoint = (LON, (ORIGIN[1] + DESTINATION[1]) / 2)
    offsets = [haversine_mi(midpoint, via(tomtom, n)) for n in range(1, 5)]
    assert offsets == pytest.approx([60, 60, 125, 125], rel=1e-3)  # 12% then 25% of 500 mi


def test_only_the_side_that_failed_is_retried(tomtom: respx.Route) -> None:
    answers(
        tomtom,
        body(route(STRAIGHT, FAST_S)),
        body(route(WEST, FAST_S * 1.1, legs=2)),  # left: distinct
        body(route(STRAIGHT, FAST_S, legs=2)),  # right: a duplicate
        body(route(EAST, FAST_S * 1.2, legs=2)),  # right again, further out: distinct
    )

    result = find()

    assert tomtom.call_count == 4
    assert len(result["routes"]) == 3
    left, right, retry = (via(tomtom, n)[0] for n in (1, 2, 3))
    assert left < LON < right < retry


def test_no_more_calls_once_three_routes_are_found(tomtom: respx.Route) -> None:
    answers(
        tomtom,
        body(route(STRAIGHT, FAST_S), route(EAST, FAST_S * 1.1)),
        body(route(WEST, FAST_S * 1.2, legs=2)),
    )

    assert len(find()["routes"]) == 3
    assert tomtom.call_count == 2


def test_a_via_point_without_a_route_counts_as_a_failed_try(tomtom: respx.Route) -> None:
    answers(
        tomtom,
        body(route(STRAIGHT, FAST_S)),
        httpx.Response(400, json=NO_ROUTE_BODY),
        body(route(EAST, FAST_S * 1.1, legs=2)),
        body(route(WEST, FAST_S * 1.2, legs=2)),
    )

    result = find()

    assert tomtom.call_count == 4
    assert len(result["routes"]) == 3


def test_no_route_for_the_trip_itself_is_raised(tomtom: respx.Route) -> None:
    answers(tomtom, httpx.Response(400, json=NO_ROUTE_BODY))

    with pytest.raises(NoRouteFound):
        find()
    assert tomtom.call_count == 1


def _durations(result: dict[str, Any]) -> list[float]:
    return [r["duration_s"] for r in result["routes"]]


def test_a_route_1_6x_slower_is_dropped_and_1_5x_is_kept(tomtom: respx.Route) -> None:
    dup = body(route(STRAIGHT, FAST_S, legs=2))
    answers(
        tomtom,
        body(route(STRAIGHT, FAST_S), route(EAST, FAST_S * 1.5), route(WEST, FAST_S * 1.6)),
        dup,
        dup,
        dup,
        dup,
    )

    assert _durations(find()) == [FAST_S, FAST_S * 1.5]


@pytest.mark.parametrize(("shared", "kept"), [(0.91, 1), (0.89, 2)])
def test_routes_sharing_more_than_90_percent_are_one_route(
    tomtom: respx.Route, shared: float, kept: int
) -> None:
    dup = body(route(STRAIGHT, FAST_S, legs=2))
    other = route(detour(1 - shared), FAST_S * 1.01)
    answers(tomtom, body(route(STRAIGHT, FAST_S), other), dup, dup, dup, dup)

    result = find()

    assert len(result["routes"]) == kept
    assert result["routes"][0]["duration_s"] == FAST_S  # the faster one stays


def _candidate(coords: list[tuple[float, float]]) -> Any:  # noqa: ANN401
    return routes._Candidate(RouteCandidate(coords, [0.0] * len(coords), 1.0, 0.0, ()))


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
    [(100, 40.0, 40.0 * 0.25 / 0.12), (500, 60.0, 125.0), (1500, 150.0, 150.0 * 0.25 / 0.12)],
)
def test_via_offsets_are_clamped_to_40_150_mi_and_retries_go_further(
    distance_mi: float, first: float, retry: float
) -> None:
    destination = (LON, LAT0 + distance_mi / MILES_PER_DEGREE_LAT)

    offsets = routes.via_offsets_mi((LON, LAT0), destination)

    assert offsets == pytest.approx((first, retry), rel=1e-3)


def wiggly_route(length_mi: float, vertices: int) -> list[tuple[float, float]]:
    """A road that bends at several scales, with metre-scale jitter, like TomTom polylines.

    Real roads meander at many scales; a single sine would make every bend equally far from
    the chord, which is RDP's quadratic worst case and nothing like a road.
    """
    coords = []
    for i in range(vertices):
        mile = length_mi * i / (vertices - 1)
        lat = LAT0 + mile / MILES_PER_DEGREE_LAT
        east = (
            20 * math.sin(mile / 97)
            + 4 * math.sin(mile / 23)
            + 0.3 * math.sin(mile / 2.1)
            + 0.003 * math.sin(i * 12.9898)
        )
        coords.append((LON + east / MILES_PER_DEGREE_LAT / math.cos(math.radians(lat)), lat))
    return coords


def test_a_1000_mi_route_is_simplified_to_at_most_4000_vertices(tomtom: respx.Route) -> None:
    coords = wiggly_route(1000.0, 14_000)
    # Via-point answers are duplicates, so only the 1,000 mi route is returned.
    dup = body(route(coords, 60_000, legs=2))
    answers(tomtom, body(route(coords, 60_000)), dup, dup, dup, dup)

    (simplified,) = find()["routes"]

    assert 2 < len(simplified["coordinates"]) <= 4_000
    assert simplified["coordinates"][0] == [round(c, 5) for c in coords[0]]
    assert simplified["coordinates"][-1] == [round(c, 5) for c in coords[-1]]
    assert simplified["cum_s"][-1] == simplified["duration_s"] == 60_000


@pytest.mark.perf
def test_three_long_routes_are_processed_in_under_a_second(
    tomtom: respx.Route, monkeypatch: pytest.MonkeyPatch
) -> None:
    # About what TomTom sends for a 1,000 mi trip: 3 routes of 12,000 vertices.
    candidates = [
        RouteCandidate(c, [i * 5.0 for i in range(len(c))], 1000.0, 5.0 * (len(c) - 1), ())
        for c in (
            wiggly_route(1000.0, 12_000),
            [(lon + 0.5, lat) for lon, lat in wiggly_route(1000.0, 12_000)],
            [(lon - 0.5, lat) for lon, lat in wiggly_route(1000.0, 12_000)],
        )
    ]
    monkeypatch.setattr(routes.tomtom, "calculate", lambda *args: candidates)

    # Median of 3 runs: robust to one scheduler hiccup without hiding a slow typical run.
    runs = []
    for _ in range(3):
        start = time.perf_counter()
        assert len(find()["routes"]) == 3
        runs.append(time.perf_counter() - start)
    # About 0.5 s on a laptop. TomTom itself takes about 2.5 s of the 3 s NFR-P3 budget.
    assert statistics.median(runs) < 1.0
