import threading
import time
from concurrent.futures import Future

import httpx
import pytest
import respx
from django.core.cache import cache
from freezegun import freeze_time

from tests.clients.open_meteo_data import DEEPLY_NESTED, FORECAST_URL, form, point_count, respond
from truckwx.domain.forecast import HourlySeries
from truckwx.services import quota, weather
from truckwx.services.deadline import Deadline, SearchDeadlineExceeded
from truckwx.services.weather import Failure, Priority, cache_key, get_series


def distinct_points(n: int, lon: float = -100.0) -> list[tuple[float, float]]:
    return [(30.0 + i / 100, lon) for i in range(n)]


def deadline() -> Deadline:
    return Deadline(25, clock=lambda: 0.0)


def requested_sizes(route: respx.Route) -> list[int]:
    return sorted((point_count(call.request) for call in route.calls), reverse=True)


def test_230_points_go_out_as_three_requests(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    points = distinct_points(230)
    results = get_series(points, deadline())
    assert requested_sizes(route) == [100, 100, 30]
    assert len(results) == 230
    assert all(isinstance(results[cache_key(*p)], HourlySeries) for p in points)


def test_series_land_on_the_point_that_asked_for_them(respx_mock: respx.MockRouter) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        response = respond(request)
        body = response.json()
        for i, location in enumerate(body):  # tag each answer with its request position
            location["hourly"]["wind_speed_10m"][0] = float(i)
        return httpx.Response(200, json=body)

    respx_mock.post(FORECAST_URL).mock(side_effect=answer)
    points = distinct_points(150)
    results = get_series(points, deadline())
    for i, point in enumerate(points):
        series = results[cache_key(*point)]
        assert isinstance(series, HourlySeries)
        assert series.wind_mph[0] == i % 100


def test_second_call_for_the_same_points_is_served_from_cache(
    respx_mock: respx.MockRouter,
) -> None:
    route = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    points = distinct_points(120)
    first = get_series(points, deadline())
    calls = route.call_count
    second = get_series(points, deadline())
    assert route.call_count == calls
    assert second.keys() == first.keys()


def test_nearby_points_share_one_key() -> None:
    assert cache_key(32.77631, -96.79691) == cache_key(32.77629, -96.79688) == "wx:v1:32.78,-96.80"


def test_negative_zero_shares_the_zero_key() -> None:
    assert cache_key(-0.001, -0.004) == cache_key(0.0, 0.0) == "wx:v1:0.00,0.00"


def test_cache_entries_live_30_minutes(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    points = distinct_points(3)
    with freeze_time("2026-12-06 12:00:00") as frozen:
        get_series(points, deadline())
        frozen.tick(1799)
        get_series(points, deadline())
        assert route.call_count == 1
        frozen.tick(2)
        get_series(points, deadline())
        assert route.call_count == 2
    assert weather.CACHE_TTL_S == 1800


def test_duplicate_checkpoints_are_fetched_once(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    unique = distinct_points(104)
    duplicates = [(lat + 0.00001, lon - 0.00001) for lat, lon in unique[:20]]
    results = get_series(unique + duplicates, deadline())
    assert sum(requested_sizes(route)) == 104
    assert len(results) == 104


def test_failed_chunk_marks_only_its_points(respx_mock: respx.MockRouter) -> None:
    points = distinct_points(250)
    chunk_2_first_lat = str(round(points[100][0], 2))

    def answer(request: httpx.Request) -> httpx.Response:
        if form(request)["latitude"].startswith(chunk_2_first_lat + ","):
            raise httpx.ReadTimeout("slow")
        return respond(request)

    route = respx_mock.post(FORECAST_URL).mock(side_effect=answer)
    results = get_series(points, deadline())
    assert route.call_count == 4  # chunk 2 was tried twice
    for i, point in enumerate(points):
        got = results[cache_key(*point)]
        if 100 <= i < 200:
            assert got == Failure("forecast_unavailable")
        else:
            assert isinstance(got, HourlySeries)
    # Failures are not cached: the next search asks only for chunk 2 again.
    route.side_effect = respond
    get_series(points, deadline())
    assert route.call_count == 5
    assert point_count(route.calls.last.request) == 100


def test_undecodable_chunk_fails_only_its_points(respx_mock: respx.MockRouter) -> None:
    points = distinct_points(150)
    chunk_2_first_lat = str(round(points[100][0], 2))

    def answer(request: httpx.Request) -> httpx.Response:
        if form(request)["latitude"].startswith(chunk_2_first_lat + ","):
            return httpx.Response(200, text=DEEPLY_NESTED)
        return respond(request)

    respx_mock.post(FORECAST_URL).mock(side_effect=answer)
    results = get_series(points, deadline())
    assert all(isinstance(results[cache_key(*p)], HourlySeries) for p in points[:100])
    assert {results[cache_key(*p)] for p in points[100:]} == {Failure("forecast_unavailable")}


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (httpx.Response(500), "forecast_unavailable"),
        (httpx.Response(200, json={"oops": 1}), "forecast_unavailable"),
        (httpx.Response(429, headers={"Retry-After": "60"}), "quota"),
    ],
)
def test_upstream_failures_become_failures(
    respx_mock: respx.MockRouter, response: httpx.Response, reason: str
) -> None:
    respx_mock.post(FORECAST_URL).mock(return_value=response)
    points = distinct_points(5)
    results = get_series(points, deadline())
    assert set(results.values()) == {Failure(reason)}


def test_never_more_than_3_requests_in_flight(respx_mock: respx.MockRouter) -> None:
    in_flight = 0
    peak = 0
    lock = threading.Lock()

    def slow(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, peak
        with lock:
            in_flight += 1
            peak = max(peak, in_flight)
        time.sleep(0.05)
        with lock:
            in_flight -= 1
        return respond(request)

    route = respx_mock.post(FORECAST_URL).mock(side_effect=slow)
    callers = [
        threading.Thread(target=get_series, args=(distinct_points(250, lon), deadline()))
        for lon in (-100.0, -90.0)
    ]
    for caller in callers:
        caller.start()
    for caller in callers:
        caller.join()
    assert route.call_count == 6
    assert peak == weather.MAX_IN_FLIGHT == 3


@freeze_time("2026-12-06 12:00:00")
def test_quota_guard_refuses_chunks_without_calling(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    assert quota.reserve(530, 1.0)
    refused = get_series(distinct_points(100), deadline())
    assert set(refused.values()) == {Failure("quota")}
    heatmap = get_series(distinct_points(10, -90.0), deadline(), Priority.HEATMAP)
    assert set(heatmap.values()) == {Failure("quota")}
    assert route.call_count == 0
    checkpoints = get_series(distinct_points(10, -80.0), deadline(), Priority.CHECKPOINT)
    assert all(isinstance(series, HourlySeries) for series in checkpoints.values())
    assert route.call_count == 1


def test_spent_deadline_raises(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    with pytest.raises(SearchDeadlineExceeded):
        get_series(distinct_points(3), Deadline(0))


def test_deadline_that_ends_during_a_chunk_raises(respx_mock: respx.MockRouter) -> None:
    now = [0.0]

    def slow(request: httpx.Request) -> httpx.Response:
        now[0] = 25.0
        raise httpx.ReadTimeout("slow")

    respx_mock.post(FORECAST_URL).mock(side_effect=slow)
    with pytest.raises(SearchDeadlineExceeded):
        get_series(distinct_points(3), Deadline(25, clock=lambda: now[0]))


@pytest.mark.perf
def test_384_cached_points_resolve_quickly(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    points = distinct_points(384)
    get_series(points, deadline())
    assert all(cache.get(cache_key(*p)) for p in points)
    best = float("inf")
    for _ in range(5):
        start = time.perf_counter()
        get_series(points, deadline())
        best = min(best, time.perf_counter() - start)
    assert best < 0.05


def test_unfetched_skips_cached_and_in_flight_points(
    respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    points = distinct_points(30)
    get_series(points[:10], deadline())
    monkeypatch.setitem(weather._inflight, cache_key(*points[10]), (Future(), 0))

    assert weather.unfetched(points) == {cache_key(*p) for p in points[11:]}


def test_a_chunk_is_in_flight_until_it_lands(respx_mock: respx.MockRouter) -> None:
    points = distinct_points(5)
    seen: list[set[str]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(weather.unfetched(points))
        return respond(request)

    respx_mock.post(FORECAST_URL).mock(side_effect=answer)

    get_series(points, deadline())

    assert seen == [set()]  # while the call ran, its points cost nothing more
    assert not weather._inflight
    assert weather.unfetched(points) == set()  # cached


def test_a_point_another_request_is_fetching_is_fetched_once(
    respx_mock: respx.MockRouter,
) -> None:
    points = distinct_points(150)
    started = threading.Event()

    def slow(request: httpx.Request) -> httpx.Response:
        started.set()
        time.sleep(0.3)
        return respond(request)

    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=slow)
    results = []
    first = threading.Thread(target=lambda: results.append(get_series(points, deadline())))
    first.start()
    assert started.wait(5)
    second = get_series(points[50:], deadline(), Priority.HEATMAP)
    first.join()

    assert sum(point_count(call.request) for call in forecast.calls) == 150
    assert all(isinstance(series, HourlySeries) for series in second.values())
    assert len(second) == 100 and len(results[0]) == 150


def test_a_heatmap_chunk_is_cut_to_the_room_left_for_the_checkpoints(
    respx_mock: respx.MockRouter,
) -> None:
    route = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    assert quota.reserve(400, 1.0)
    nodes = distinct_points(20, -90.0)
    checkpoints = distinct_points(130)  # cold: 540 - 400 - 130 leaves 10 calls

    got = get_series(nodes, deadline(), Priority.HEATMAP, checkpoints)

    assert [isinstance(got[cache_key(*p)], HourlySeries) for p in nodes] == [True] * 10 + [
        False
    ] * 10  # the first points, which the caller ranks first
    assert point_count(route.calls[0].request) == 10
    assert quota.reserve(130, quota.CHECKPOINT_THRESHOLD)


def test_checkpoints_reserved_meanwhile_are_not_held_back_twice(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    checkpoints = distinct_points(300)
    get_series(checkpoints, deadline())  # spent 300; cached, so nothing is held back

    got = get_series(distinct_points(100, -90.0), deadline(), Priority.HEATMAP, checkpoints)

    assert all(isinstance(series, HourlySeries) for series in got.values())  # 400 <= 420


def test_a_point_that_lands_while_waiting_for_the_lock_is_not_fetched_again(
    respx_mock: respx.MockRouter,
) -> None:
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    point = distinct_points(1)[0]
    landed = get_series([point], deadline())[cache_key(*point)]
    cache.clear()
    results: list[dict[str, weather.Result]] = []

    with quota.lock:  # another request holds the lock, its chunk about to land
        waiting = threading.Thread(target=lambda: results.append(get_series([point], deadline())))
        waiting.start()
        time.sleep(0.2)
        cache.set(cache_key(*point), landed)  # it landed: cached, and out of flight
    waiting.join()

    assert forecast.call_count == 1  # only the first fetch
    assert isinstance(results[0][cache_key(*point)], HourlySeries)
