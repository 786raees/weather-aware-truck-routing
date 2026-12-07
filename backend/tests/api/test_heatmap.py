"""`POST /api/v1/heatmap` (ARCHITECTURE §3.5), end to end on mocked upstreams."""

import gzip
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
import respx
from django.core.cache import cache
from django.test import Client
from pytest_django.fixtures import Settings

from tests.api.error_shape import assert_error
from tests.api.heatmap_decode import MISSING, UNKNOWN, decode
from tests.api.scenarios import (
    BOISE_CITY_GAP,
    GUSTY_NODE,
    NOW,
    PASSING_SNOW_NODE,
    SCENARIOS,
    Scenario,
    location,
    mocked_upstreams,
)
from tests.clients.open_meteo_data import FORECAST_URL, form
from tests.services.test_assessment import SlowClock
from tests.services.test_heatmap import varied
from truckwx.api import views
from truckwx.api.throttling import ScoringThrottle
from truckwx.clients.open_meteo import _series
from truckwx.domain.classify import classify
from truckwx.domain.explain import shown_weather
from truckwx.domain.forecast import slot_weather
from truckwx.domain.risk import RiskLevel, UnknownReason
from truckwx.services import heatmap as heatmap_service
from truckwx.services import quota, weather
from truckwx.services.deadline import Deadline

PATH = "/api/v1/heatmap"
REFERENCE = SCENARIOS["reference"]
SCALES = {"wind": 10, "gust": 10, "rain": 1000, "snow": 100}


@pytest.fixture(autouse=True)
def _frozen_now(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("django.utils.timezone.now", lambda: NOW)


@pytest.fixture(autouse=True)
def _upstreams(settings: Settings) -> None:
    settings.TOMTOM_API_KEY = "test-tomtom-key-never-shown"
    settings.TOMTOM_BASE_URL = "https://api.tomtom.com"
    settings.OPEN_METEO_API_KEY = ""
    settings.OPEN_METEO_BASE_URL = "https://api.open-meteo.com"


class QuotaClock:
    """`time` for the quota guard, so a test knows which minute window it is in."""

    def __init__(self, now: float) -> None:
        self.now = now

    def time(self) -> float:
        return self.now


def route_set(client: Client, scenario: Scenario) -> list[dict[str, Any]]:
    with mocked_upstreams(scenario):
        response = client.post("/api/v1/routes", scenario.routes_request(), "application/json")
    assert response.status_code == 200, response.content
    return response.json()["routes"]


def post(client: Client, body: dict[str, Any], path: str = PATH) -> Any:  # noqa: ANN401
    return client.post(path, body, content_type="application/json")


def mapped(client: Client, scenario: Scenario, **changes: Any) -> Any:  # noqa: ANN401
    routes = route_set(client, scenario)
    with mocked_upstreams(scenario):
        response = post(client, scenario.heatmap_request(routes, **changes))
    assert response.status_code == 200, response.content
    return response.json()


# --- AC 1: 49 departure-anchored hours.


def test_hours_are_49_slots_from_departure(client: Client) -> None:
    body = mapped(client, REFERENCE, departure_at="2026-12-08T08:15:00-06:00")

    hours = body["hours"]
    assert [h["offset_h"] for h in hours] == list(range(49))
    assert hours[0]["slot_start"] == "2026-12-08T08:00:00-06:00"
    assert hours[6]["slot_start"] == "2026-12-08T14:00:00-06:00"  # 14:15 is in the 14:00 hour
    assert hours[48]["slot_start"] == "2026-12-10T08:00:00-06:00"


def test_a_departure_3_h_later_shifts_every_slot_3_h(client: Client) -> None:
    early = mapped(client, REFERENCE, departure_at="2026-12-08T08:15:00-06:00")["hours"]
    late = mapped(client, REFERENCE, departure_at="2026-12-08T11:15:00-06:00")["hours"]

    for before, after in zip(early, late, strict=True):
        shift = datetime.fromisoformat(after["slot_start"]) - datetime.fromisoformat(
            before["slot_start"]
        )
        assert shift == timedelta(hours=3)


def test_slot_starts_are_in_the_trip_zone(client: Client) -> None:
    body = mapped(client, SCENARIOS["partial"])  # Denver -> Kansas City, Mountain time

    assert body["hours"][0]["slot_start"] == "2026-12-08T07:00:00-07:00"


# --- AC 2: the 47.2 mph node, with the load rule.


@pytest.mark.parametrize(("load_lb", "level"), [(42_000, "NO_TRAVEL"), (20_000, "SEVERE")])
def test_the_47_mph_node_is_coloured_by_the_load(client: Client, load_lb: int, level: str) -> None:
    decoded = decode(mapped(client, REFERENCE, load_lb=load_lb))
    n = decoded.node(*GUSTY_NODE)

    for hour in range(49):
        assert decoded.level("overall", hour, n) == RiskLevel[level]
        assert decoded.level("wind", hour, n) == RiskLevel[level]
        assert decoded.value("wind", hour, n) == 472
        assert decoded.value("gust", hour, n) == 614  # display only, no level of its own


def test_rain_and_snow_layers_show_only_their_own_variable(client: Client) -> None:
    decoded = decode(mapped(client, REFERENCE))
    n = decoded.node(*GUSTY_NODE)
    series = _series(location(*GUSTY_NODE, REFERENCE.zones))
    departure = datetime.fromisoformat(REFERENCE.departure_at)

    for hour in range(49):
        slot = slot_weather(series, departure + timedelta(hours=hour))
        assert not isinstance(slot, UnknownReason)
        risk = classify(slot.sample(), REFERENCE.load_lb)
        assert decoded.level("rain", hour, n) == risk.rain_level
        assert decoded.level("snow", hour, n) == risk.snow_level
        # The 47.2 mph wind sets the overall level; rain and snow stay at their own.
        assert decoded.level("rain", hour, n) < decoded.level("overall", hour, n)


# --- AC 3: decoding reproduces the classification exactly.


def test_every_node_and_hour_decodes_to_what_the_domain_classifies(client: Client) -> None:
    body = mapped(client, REFERENCE)
    decoded = decode(body)
    departure = datetime.fromisoformat(REFERENCE.departure_at)
    load = REFERENCE.load_lb

    assert decoded.levels.shape == decoded.values.shape == (4, 49, len(decoded.nodes))
    for n in range(len(decoded.nodes)):
        series = _series(location(*decoded.position(n), REFERENCE.zones))
        for hour in range(49):
            slot = slot_weather(series, departure + timedelta(hours=hour))
            assert not isinstance(slot, UnknownReason)
            risk = classify(slot.sample(), load)
            levels = (risk.level, risk.wind_level, risk.rain_level, risk.snow_level)
            assert tuple(decoded.levels[:, hour, n]) == tuple(
                UNKNOWN if level is None else level for level in levels
            )
            shown = shown_weather(slot, risk, load)
            numbers = (shown.wind_mph, shown.gust_mph, shown.rain_in_hr, shown.snow_in_hr)
            assert tuple(decoded.values[:, hour, n]) == tuple(
                MISSING if number is None else round(number * scale)
                for number, scale in zip(numbers, SCALES.values(), strict=True)
            )


def test_a_node_without_data_is_unknown_and_missing_never_low(client: Client) -> None:
    body = mapped(client, REFERENCE)
    decoded = decode(body)
    gap = [n for n in range(len(decoded.nodes)) if BOISE_CITY_GAP.contains(*decoded.position(n))]

    assert len(gap) == 1
    assert body["coverage"] == {
        "nodes": len(decoded.nodes),
        "unknown_nodes": 1,
        "partial": False,
        "retry_after_s": None,
    }
    assert (decoded.levels[:, :, gap[0]] == UNKNOWN).all()
    assert (decoded.values[:, :, gap[0]] == MISSING).all()


# --- AC 5: the coarse lattice is reported in the response.


def test_the_long_trip_reports_the_coarse_lattice(client: Client) -> None:
    body = mapped(client, SCENARIOS["long_trip"])

    assert body["lattice"]["step_deg"] in (1.0, 2.0)
    assert decode(body).step_deg == body["lattice"]["step_deg"]
    assert decode(body).nodes  # and the nodes decode on that lattice


# --- Scrubbing: a node whose weather changes over the 49 hours.


def test_the_passing_snow_node_changes_colour_with_the_hour(client: Client) -> None:
    decoded = decode(mapped(client, REFERENCE))
    n = decoded.node(*PASSING_SNOW_NODE)

    snow = [decoded.level("snow", hour, n) for hour in range(49)]
    assert snow[6:18] == [RiskLevel.HIGH] * 12  # departure + 6 h for 12 h
    assert RiskLevel.HIGH not in snow[:6] + snow[18:]
    assert [decoded.value("snow", hour, n) for hour in (5, 6)] != [120, 120]


# --- AC 6: payload size (NFR-P8).


def test_the_reference_response_is_at_most_150_kb_gzipped(client: Client) -> None:
    routes = route_set(client, REFERENCE)
    # Distinct weather at every node and hour, so the few recordings the fixtures edit
    # cannot make the payload compress better than a real day's.
    with respx.mock() as upstream:
        upstream.post(FORECAST_URL).mock(side_effect=varied)
        response = post(client, REFERENCE.heatmap_request(routes))

    assert response.status_code == 200, response.content
    assert len(decode(response.json()).nodes) == 165
    assert len(gzip.compress(response.content)) <= 150 * 1024


# --- AC 7: the heatmap takes the room the checkpoints leave (ADR-07).


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> QuotaClock:
    clock = QuotaClock(NOW.timestamp() + 18)  # 18 s into a minute window
    monkeypatch.setattr(quota, "time", clock)
    return clock


@pytest.fixture
def refusals(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The threshold of every chunk the quota guard refuses."""
    refused: list[float] = []
    real = quota.reserve

    def reserve(calls: int, threshold: float, held_back: int = 0) -> bool:
        ok = real(calls, threshold, held_back)
        if not ok:
            refused.append(threshold)
        return ok

    monkeypatch.setattr(quota, "reserve", reserve)
    return refused


def test_with_no_room_left_the_heatmap_waits_and_assessments_proceed(
    client: Client, clock: QuotaClock
) -> None:
    routes = route_set(client, REFERENCE)
    assert quota.reserve(450, 1.0)  # 75% of the 600 calls a minute: past the heatmap's 70%

    with mocked_upstreams(REFERENCE) as upstream:
        refused = post(client, REFERENCE.heatmap_request(routes))
        assert not upstream["open_meteo"].called
        scored = post(client, REFERENCE.assessments_request(routes), "/api/v1/assessments")

    error = assert_error(refused, 503, "upstream_quota_exhausted")
    assert error["details"] == {"upstream": "weather", "retry_after_s": 42}
    assert refused["Retry-After"] == "42"
    assert error["message"] == "Too many searches. Try again in 42 s."
    assert scored.status_code == 200, scored.content
    assert scored.json()["partial_data"]["unknown_checkpoints"] == 1  # the recorded gap only


def test_with_little_room_left_the_heatmap_is_partial_with_a_refresh_time(
    client: Client, clock: QuotaClock
) -> None:
    routes = route_set(client, REFERENCE)
    assert quota.reserve(420 - 5, 1.0)  # room for 5 nodes: fewer than even the 2° step has

    with mocked_upstreams(REFERENCE):
        body = post(client, REFERENCE.heatmap_request(routes)).json()

    assert body["lattice"]["step_deg"] == 2.0
    assert body["coverage"]["partial"] is True
    assert body["coverage"]["retry_after_s"] == 42
    assert body["coverage"]["unknown_nodes"] == body["coverage"]["nodes"] - 5
    assert (decode(body).levels == UNKNOWN).any(axis=(0, 1)).sum() == body["coverage"]["nodes"] - 5


def _known_nodes(body: dict[str, Any]) -> set[tuple[int, int]]:
    decoded = decode(body)
    return {
        decoded.nodes[n]
        for n in range(len(decoded.nodes))
        if (decoded.levels[0, :, n] != UNKNOWN).any()
    }


def test_a_heatmap_repeated_in_the_spent_minute_is_the_same_partial(
    client: Client, clock: QuotaClock
) -> None:
    trip = SCENARIOS["long_trip"]
    routes = route_set(client, trip)

    with mocked_upstreams(trip):
        scored = post(client, trip.assessments_request(routes), "/api/v1/assessments")
        assert scored.status_code == 200
        first = post(client, trip.heatmap_request(routes))
        assert quota.room(quota.HEATMAP_THRESHOLD)["m"] == 0
        clock.now += 10  # the user changes the load: no room left, 71 nodes cached
        again = post(client, trip.heatmap_request(routes, load_lb=20_000))

    assert first.status_code == again.status_code == 200, again.content
    assert again.json()["lattice"]["step_deg"] == 2.0
    assert again.json()["coverage"]["partial"] is True
    assert len(_known_nodes(again.json())) == 71
    assert _known_nodes(again.json()) == _known_nodes(first.json())


def test_two_heatmaps_of_one_search_at_once_both_serve_the_partial(
    client: Client, clock: QuotaClock, refusals: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    # The checkpoints, then one heatmap's 71 nodes, take the minute; the second heatmap
    # plans while those nodes are in flight or cached, with no room left for the rest.
    trip = SCENARIOS["long_trip"]
    routes = route_set(client, trip)
    first_reserved = threading.Event()
    real_reserve_up_to = quota.reserve_up_to

    def reserve_up_to(calls: int, threshold: float, held_back: int = 0) -> int:
        granted = real_reserve_up_to(calls, threshold, held_back)
        if granted:
            first_reserved.set()
        return granted

    monkeypatch.setattr(quota, "reserve_up_to", reserve_up_to)

    def second_heatmap() -> Any:  # noqa: ANN401
        assert first_reserved.wait(10)
        return post(Client(), trip.heatmap_request(routes))

    with mocked_upstreams(trip) as upstream, ThreadPoolExecutor(max_workers=3) as browser:
        upstream["open_meteo"].side_effect = _answer_after(trip, 1.0)
        scored = post(client, trip.assessments_request(routes), "/api/v1/assessments")
        first = browser.submit(post, Client(), trip.heatmap_request(routes))
        second = browser.submit(second_heatmap)
        mapped = [first.result(), second.result()]

    assert scored.json()["partial_data"]["unknown_checkpoints"] == 0
    assert [m.status_code for m in mapped] == [200, 200], mapped[1].content
    assert mapped[0].json()["coverage"] == mapped[1].json()["coverage"]
    assert mapped[0].json()["coverage"]["partial"] is True
    assert _known_nodes(mapped[0].json()) == _known_nodes(mapped[1].json())
    assert quota.CHECKPOINT_THRESHOLD not in refusals


def test_after_a_long_trips_checkpoints_the_heatmap_is_coarser_not_refused(
    client: Client, clock: QuotaClock, refusals: list[float]
) -> None:
    trip = SCENARIOS["long_trip"]
    routes = route_set(client, trip)

    with mocked_upstreams(trip):
        scored = post(client, trip.assessments_request(routes), "/api/v1/assessments")
        mapped_ = post(client, trip.heatmap_request(routes))
        rescored = post(  # a load change re-scores from the cache
            client, trip.assessments_request(routes, load_lb=20_000), "/api/v1/assessments"
        )

    assert mapped_.status_code == 200, mapped_.content
    assert mapped_.json()["lattice"]["step_deg"] > 0.5
    assert scored.json()["partial_data"]["unknown_checkpoints"] == 0
    assert rescored.json()["partial_data"]["unknown_checkpoints"] == 0
    assert quota.CHECKPOINT_THRESHOLD not in refusals


def test_a_heatmap_reserving_first_leaves_the_checkpoints_their_room(
    client: Client, clock: QuotaClock, refusals: list[float]
) -> None:
    # QA's race: the heatmap reserves 1.5 s before the long trip's assessments.
    trip = SCENARIOS["long_trip"]
    routes = route_set(client, trip)

    with mocked_upstreams(trip):
        mapped_ = post(client, trip.heatmap_request(routes))
        clock.now += 1.5
        scored = post(client, trip.assessments_request(routes), "/api/v1/assessments")

    assert mapped_.status_code == scored.status_code == 200
    assert scored.json()["partial_data"]["unknown_checkpoints"] == 0
    assert quota.CHECKPOINT_THRESHOLD not in refusals


def _answer_after(trip: Scenario, seconds: float) -> Callable[[httpx.Request], httpx.Response]:
    """Open-Meteo answering `trip`'s weather `seconds` after each call."""

    def answer(request: httpx.Request) -> httpx.Response:
        time.sleep(seconds)
        fields = form(request)
        points = zip(
            map(float, fields["latitude"].split(",")),
            map(float, fields["longitude"].split(",")),
            strict=True,
        )
        answers = [location(*p, trip.zones) for p in points]
        return httpx.Response(200, json=answers if len(answers) > 1 else answers[0])

    return answer


@pytest.mark.parametrize(
    ("name", "interval_mi", "step", "partial"),
    # The long trip's 349 checkpoints leave the heatmap 71 of the 109 calls its 2° step
    # needs; Dallas -> Denver's 196 leave room for all 165 nodes at 0.5°.
    [("long_trip", 25, 2.0, True), ("reference", 10, 0.5, False)],
)
def test_sent_at_once_the_heatmap_matches_the_one_after_the_other_answer(
    client: Client,
    clock: QuotaClock,
    refusals: list[float],
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    interval_mi: int,
    step: float,
    partial: bool,
) -> None:
    # QA's race: both requests at once, cold, Open-Meteo taking 0.3 s, and every checkpoint
    # chunk reserved after the heatmap planned its step but before its first chunk.
    trip = SCENARIOS[name]
    routes = route_set(client, trip)
    heatmap_body = trip.heatmap_request(routes, interval_mi=interval_mi)
    assess_body = trip.assessments_request(routes, interval_mi=interval_mi)
    checkpoint_calls = len(
        weather.unfetched(
            heatmap_service.checkpoint_points(
                routes, datetime.fromisoformat(trip.departure_at), interval_mi
            )
        )
    )
    planned, reserved = threading.Event(), threading.Event()
    spent = [0]
    real_reserve, real_get_series = quota.reserve, heatmap_service.get_series

    def reserve(calls: int, threshold: float, held_back: int = 0) -> bool:
        ok = real_reserve(calls, threshold, held_back)
        if ok and threshold == quota.CHECKPOINT_THRESHOLD:
            spent[0] += calls
            if spent[0] >= checkpoint_calls:
                reserved.set()
        return ok

    def get_series_after_the_checkpoints(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        planned.set()
        assert reserved.wait(10)
        return real_get_series(*args, **kwargs)

    monkeypatch.setattr(quota, "reserve", reserve)
    monkeypatch.setattr(heatmap_service, "get_series", get_series_after_the_checkpoints)

    def assessments() -> Any:  # noqa: ANN401
        assert planned.wait(10)
        return post(Client(), assess_body, "/api/v1/assessments")

    with mocked_upstreams(trip) as upstream, ThreadPoolExecutor(max_workers=2) as browser:
        upstream["open_meteo"].side_effect = _answer_after(trip, 0.3)
        mapping = browser.submit(post, Client(), heatmap_body)
        scoring = browser.submit(assessments)
        at_once, scored = mapping.result(), scoring.result()

    monkeypatch.setattr(heatmap_service, "get_series", real_get_series)
    cache.clear()  # cold again, in the same minute window: checkpoints, then the heatmap
    with mocked_upstreams(trip):
        scored_in_turn = post(client, assess_body, "/api/v1/assessments")
        in_turn = post(client, heatmap_body)

    assert at_once.status_code == scored.status_code == in_turn.status_code == 200
    # Only the fixture's recorded gaps are UNKNOWN, as when nothing ran at the same time.
    assert scored.json()["partial_data"] == scored_in_turn.json()["partial_data"]
    assert quota.CHECKPOINT_THRESHOLD not in refusals
    for key in ("lattice", "nodes", "levels", "coverage"):
        assert at_once.json()[key] == in_turn.json()[key], key
    assert at_once.json()["lattice"]["step_deg"] == step
    assert at_once.json()["coverage"]["partial"] is partial


@pytest.mark.parametrize(("name", "interval_mi"), [("long_trip", 25), ("reference", 10)])
@pytest.mark.parametrize("heatmap_first", [True, False])
def test_cold_searches_are_served_on_the_first_try(
    client: Client,
    clock: QuotaClock,
    refusals: list[float],
    name: str,
    interval_mi: int,
    heatmap_first: bool,
) -> None:
    trip = SCENARIOS[name]
    routes = route_set(client, trip)
    requests = [
        (PATH, trip.heatmap_request(routes, interval_mi=interval_mi)),
        ("/api/v1/assessments", trip.assessments_request(routes, interval_mi=interval_mi)),
    ]

    with mocked_upstreams(trip):
        answers = {
            path: post(client, body, path)
            for path, body in requests[:: 1 if heatmap_first else -1]
        }

    mapped_, scored = answers[PATH], answers["/api/v1/assessments"]
    assert mapped_.status_code == scored.status_code == 200
    assert quota.CHECKPOINT_THRESHOLD not in refusals
    # Only the long trip with its 349 checkpoints fetched first leaves the heatmap less than
    # the 109 calls its 2° lattice needs (420 - 349 = 71): a partial map, still on the first try.
    assert mapped_.json()["coverage"]["partial"] is (name == "long_trip" and not heatmap_first)


def test_after_the_wait_the_heatmap_is_served(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes = route_set(client, REFERENCE)
    clock = QuotaClock(NOW.timestamp() + 18)
    monkeypatch.setattr(quota, "time", clock)
    assert quota.reserve(450, 1.0)

    with mocked_upstreams(REFERENCE):
        wait = post(client, REFERENCE.heatmap_request(routes)).json()["error"]["details"]
        clock.now += wait["retry_after_s"]
        served = post(client, REFERENCE.heatmap_request(routes))

    assert served.status_code == 200, served.content


def test_an_open_meteo_429_also_answers_503(client: Client) -> None:
    routes = route_set(client, REFERENCE)
    with respx.mock() as upstream:
        upstream.post(FORECAST_URL).mock(return_value=httpx.Response(429))
        response = post(client, REFERENCE.heatmap_request(routes))

    error = assert_error(response, 503, "upstream_quota_exhausted")
    assert 1 <= error["details"]["retry_after_s"] <= 60
    assert response["Retry-After"] == str(error["details"]["retry_after_s"])


# --- AC 8: a failed chunk makes UNKNOWN nodes, never a failed request.


def test_a_failed_chunk_gives_unknown_nodes_and_a_200(client: Client) -> None:
    routes = route_set(client, REFERENCE)
    failed: list[tuple[float, float]] = []

    def flaky(request: httpx.Request) -> httpx.Response:
        fields = form(request)
        lats = [float(v) for v in fields["latitude"].split(",")]
        lons = [float(v) for v in fields["longitude"].split(",")]
        if GUSTY_NODE in zip(lats, lons, strict=True):
            failed.extend(zip(lats, lons, strict=True))
            return httpx.Response(500, json={"error": True, "reason": "Recorded outage"})
        return httpx.Response(
            200, json=[location(*p, REFERENCE.zones) for p in zip(lats, lons, strict=True)]
        )

    with respx.mock() as upstream:
        upstream.post(FORECAST_URL).mock(side_effect=flaky)
        response = post(client, REFERENCE.heatmap_request(routes))

    assert response.status_code == 200, response.content
    body = response.json()
    decoded = decode(body)
    lost = {decoded.node(lat, lon) for lat, lon in failed}
    gap = {n for n in range(len(decoded.nodes)) if BOISE_CITY_GAP.contains(*decoded.position(n))}
    assert len(lost) == 100  # one whole chunk
    assert body["coverage"]["unknown_nodes"] == len(lost | gap)
    for n in lost:
        assert (decoded.levels[:, :, n] == UNKNOWN).all()  # never coloured as LOW
        assert (decoded.values[:, :, n] == MISSING).all()


def test_weather_down_gives_every_node_unknown(client: Client) -> None:
    body = mapped(client, SCENARIOS["withheld"])

    assert body["coverage"]["unknown_nodes"] == body["coverage"]["nodes"] > 0
    assert (decode(body).levels == UNKNOWN).all()


# --- The response shape, validation and errors.


def test_the_body_has_the_architecture_shape(client: Client) -> None:
    body = mapped(client, REFERENCE)

    assert set(body) == {
        "lattice",
        "nodes",
        "hours",
        "levels",
        "values",
        "corridor",
        "coverage",
        "attribution",
    }
    assert set(body["lattice"]) == {"lat0", "lon0", "step_deg", "i_min", "j_min", "rows", "cols"}
    assert body["lattice"]["step_deg"] == 0.5
    assert set(body["coverage"]) == {"nodes", "unknown_nodes", "partial", "retry_after_s"}
    assert body["coverage"]["partial"] is False and body["coverage"]["retry_after_s"] is None
    assert body["corridor"]["type"] == "MultiPolygon"
    assert body["attribution"] == "Weather data by Open-Meteo.com (CC BY 4.0)"
    decoded = decode(body)
    local = [
        (i - body["lattice"]["i_min"]) * body["lattice"]["cols"] + j - body["lattice"]["j_min"]
        for i, j in decoded.nodes
    ]
    assert local == sorted(set(local))  # ascending, no node twice
    rows = {i for i, _ in decoded.nodes}
    assert max(rows) - min(rows) + 1 == body["lattice"]["rows"]


def test_the_corridor_surrounds_every_route(client: Client) -> None:
    from shapely.geometry import Point, shape

    routes = route_set(client, REFERENCE)
    with mocked_upstreams(REFERENCE):
        body = post(client, REFERENCE.heatmap_request(routes)).json()

    corridor = shape(body["corridor"])
    assert corridor.is_valid
    for route in routes:
        for lon, lat in route["coordinates"][::25]:
            assert corridor.contains(Point(lon, lat))


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"load_lb": 80_001}, "load_lb"),
        ({"load_lb": "42000"}, "load_lb"),
        ({"departure_at": "2026-12-08T08:00:00"}, "departure_at"),
        ({"departure_at": "2026-12-11T08:00:00-06:00"}, "departure_at"),
        ({"timezone": "Europe/Paris"}, "timezone"),
        ({"scenario": "winter_storm"}, "scenario"),
        ({"routes": []}, "routes"),
        ({"interval_mi": 15}, "interval_mi"),
    ],
)
def test_invalid_input_is_400_with_the_field(
    client: Client, changes: dict[str, Any], field: str
) -> None:
    body = {**REFERENCE.heatmap_request(route_set(client, REFERENCE)), **changes}

    error = assert_error(post(client, body), 400, "invalid_input")
    assert field in error["details"]["fields"]


def test_routes_are_validated_like_assessments(client: Client) -> None:
    routes = route_set(client, REFERENCE)
    swapped = [routes[1], routes[0], routes[2]]

    error = assert_error(post(client, REFERENCE.heatmap_request(swapped)), 400, "invalid_input")
    assert "routes" in error["details"]["fields"]


def test_heatmap_is_throttled_with_the_scoring_scope(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        ScoringThrottle, "THROTTLE_RATES", {**ScoringThrottle.THROTTLE_RATES, "scoring": "1/10m"}
    )

    assert_error(post(client, {}, "/api/v1/assessments"), 400, "invalid_input")
    response = post(client, {})  # the same per-IP budget as /assessments

    error = assert_error(response, 429, "rate_limited")
    assert response["Retry-After"] == str(error["details"]["retry_after_s"])


def test_a_heatmap_past_the_deadline_answers_504(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes = route_set(client, REFERENCE)
    clock = SlowClock()
    monkeypatch.setattr(views, "Deadline", lambda: Deadline(clock=clock))

    with respx.mock() as upstream:
        upstream.post(FORECAST_URL).mock(side_effect=clock.stall)
        response = post(client, REFERENCE.heatmap_request(routes))

    assert_error(response, 504, "search_deadline_exceeded")


def test_get_is_not_allowed(client: Client) -> None:
    assert_error(client.get(PATH), 405, "method_not_allowed")


def test_server_timing_is_sent(client: Client) -> None:
    routes = route_set(client, REFERENCE)
    with mocked_upstreams(REFERENCE):
        response = post(client, REFERENCE.heatmap_request(routes))

    assert response["Server-Timing"].startswith("app;dur=")


# --- NFR-P4: a cold search, with Open-Meteo at its recorded latency.

# Measured live on 2026-12-06: Open-Meteo answers a call of up to 100 points in about 0.9 s,
# and /routes takes 2.74 s at the median (ARCHITECTURE §4.2).
OPEN_METEO_CALL_S = 0.9
ROUTES_P50_S = 2.74
FULL_RESULT_P50_S = 6.0  # NFR-P4, cold


@pytest.mark.perf
def test_a_cold_search_leaves_routes_their_share_of_the_6_s_budget(client: Client) -> None:
    routes = route_set(client, REFERENCE)

    def slow(request: httpx.Request) -> httpx.Response:
        time.sleep(OPEN_METEO_CALL_S)
        fields = form(request)
        points = zip(
            map(float, fields["latitude"].split(",")),
            map(float, fields["longitude"].split(",")),
            strict=True,
        )
        answers = [location(*p, REFERENCE.zones) for p in points]
        return httpx.Response(200, json=answers if len(answers) > 1 else answers[0])

    with respx.mock() as upstream, ThreadPoolExecutor(max_workers=2) as browser:
        upstream.post(FORECAST_URL).mock(side_effect=slow)
        started = time.perf_counter()
        # The browser sends both at once, each on its own connection.
        scored = browser.submit(
            post, Client(), REFERENCE.assessments_request(routes), "/api/v1/assessments"
        )
        mapped_ = browser.submit(post, Client(), REFERENCE.heatmap_request(routes))
        assert scored.result().status_code == mapped_.result().status_code == 200
        both_s = time.perf_counter() - started

    assert both_s < FULL_RESULT_P50_S - ROUTES_P50_S, both_s
