"""The heatmap service: corridor, lattice nodes, 49 hours x 4 layers (ARCHITECTURE §3.5, §4)."""

import base64
import gzip
import itertools
import json
import math
import random
import statistics
import threading
import time
from array import array
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest import mock
from zoneinfo import ZoneInfo

import httpx
import numpy as np
import pytest
import respx
import shapely

from tests.api.scenarios import polyline
from tests.clients.open_meteo_data import FORECAST_URL, RECORDED, form, respond
from tests.domain.routes import MILES_PER_DEGREE_LAT
from truckwx.api.serializers import heatmap_body
from truckwx.clients.errors import UpstreamRateLimited
from truckwx.clients.http import RETRY_AFTER_CAP_S
from truckwx.domain import classify as classify_module
from truckwx.domain.forecast import HourlySeries
from truckwx.domain.geometry import haversine_mi
from truckwx.domain.lattice import node_position
from truckwx.domain.risk import RiskLevel
from truckwx.domain.thresholds import CORRIDOR_HALF_WIDTH_MI
from truckwx.services import heatmap, quota, weather
from truckwx.services.deadline import Deadline
from truckwx.services.heatmap import (
    HEATMAP_MAX_NODES,
    LATTICE_STEPS,
    MISSING_VALUE,
    UNKNOWN_LEVEL,
    build,
    classify_nodes,
    corridor_area,
    corridor_nodes,
)
from truckwx.services.weather import Failure, cache_key, get_series

DEPARTURE = datetime(2026, 12, 8, 14, 15, tzinfo=UTC)  # the recordings cover Dec 6-13
SERIES_START = int(datetime(2026, 12, 6, tzinfo=UTC).timestamp())
HOURS = 8 * 24
LOAD = 42_000
LatLon = tuple[float, float]


def route(*waypoints: LatLon) -> list[tuple[float, float]]:
    """`[lon, lat]` vertices every half mile through the waypoints."""
    return polyline(waypoints)


def meridian_route(
    lon: float, south: float = 35.0, north: float = 40.0
) -> list[tuple[float, float]]:
    return route((south, lon), (north, lon))


# Denver -> Chicago, about 1,000 mi: I-76/I-80, I-70/I-55 and US-36/I-72.
DENVER, CHICAGO = (39.7392, -104.9903), (41.8781, -87.6298)
DENVER_CHICAGO = [
    route(
        DENVER,
        (40.6, -103.0),
        (40.8, -100.0),
        (41.26, -95.93),
        (41.59, -93.62),
        (41.52, -90.58),
        CHICAGO,
    ),
    route(
        DENVER,
        (39.26, -103.69),
        (38.88, -99.33),
        (39.10, -94.58),
        (38.63, -90.20),
        (40.48, -88.99),
        CHICAGO,
    ),
    route(
        DENVER,
        (39.77, -102.26),
        (39.83, -98.55),
        (39.77, -94.85),
        (39.71, -91.36),
        (39.78, -89.65),
        (40.48, -88.99),
        CHICAGO,
    ),
]


def _zigzag(sign: int) -> list[tuple[float, float]]:
    # Eight legs across a 3° band on one side of the straight route.
    return route(
        (35.0, -112.0),
        *((35.0 + sign * 3.0 * (k % 2), -112.0 + 26.4 * k / 8) for k in range(1, 8)),
        (35.0, -85.6),
    )


# A 1,500 mi trip whose two alternatives zig-zag away from the straight route on either side.
ZIGZAG_1500 = [route((35.0, -112.0), (35.0, -85.6)), _zigzag(1), _zigzag(-1)]


def _due_east(lat: float, miles: float = 1500.0) -> list[tuple[float, float]]:
    span = miles / (MILES_PER_DEGREE_LAT * math.cos(math.radians(lat)))
    return route((lat, -112.0), (lat, -112.0 + span))


# Three 1,330 mi routes 1.8° apart: exactly the node cap, so the fine lattice is kept.
AT_CAP = [_due_east(33.0, 1330.0), _due_east(34.8, 1330.0), _due_east(36.6, 1330.0)]


def length_mi(coords: list[tuple[float, float]]) -> float:
    return sum(haversine_mi(a, b) for a, b in itertools.pairwise(coords))


def distance_to_routes_mi(
    lat: float, lon: float, routes: list[list[tuple[float, float]]]
) -> float:
    # Vertices are half a mile apart, so the nearest vertex is within 0.25 mi of the line.
    return min(haversine_mi((lon, lat), vertex) for coords in routes for vertex in coords)


def deadline() -> Deadline:
    return Deadline(clock=lambda: 0.0)


def varied_series(n: int, seed: int = 20261208) -> list[HourlySeries]:
    """`n` forecasts that differ at every hour, at Open-Meteo's precision: the slowest
    to classify and the least compressible payload."""
    rng = random.Random(seed)

    def hourly(high: float, decimals: int, wet: float = 1.0) -> array[float]:
        return array(
            "f",
            [
                round(rng.uniform(0, high), decimals) if rng.random() < wet else 0.0
                for _ in range(HOURS)
            ],
        )

    return [
        HourlySeries(
            SERIES_START,
            hourly(60, 1),
            hourly(80, 1),
            hourly(1.2, 3, wet=0.4),
            hourly(0.3, 3, wet=0.2),
            hourly(3.5, 2, wet=0.3),
        )
        for _ in range(n)
    ]


def varied(request: httpx.Request) -> httpx.Response:
    """Open-Meteo answering each point with its own varied, recorded-shape forecast."""
    fields = form(request)
    lats = [float(v) for v in fields["latitude"].split(",")]
    lons = [float(v) for v in fields["longitude"].split(",")]
    answers = []
    for lat, lon in zip(lats, lons, strict=True):
        (series,) = varied_series(1, seed=round(lat * 1000) * 1_000_000 + round(lon * 1000))
        answer: dict[str, Any] = {**RECORDED[0], "latitude": lat, "longitude": lon}
        answer["hourly"] = {
            "time": [SERIES_START + 3600 * h for h in range(HOURS)],
            "wind_speed_10m": list(series.wind_mph),
            "wind_gusts_10m": list(series.gust_mph),
            "rain": list(series.rain_in_hr),
            "showers": list(series.showers_in_hr),
            "snowfall": list(series.snowfall_in_hr),
        }
        answers.append(answer)
    return httpx.Response(200, json=answers if len(answers) > 1 else answers[0])


def constant(wind: float, rain: float = 0.0, snow: float = 0.0, gust: float = 0.0) -> HourlySeries:
    return HourlySeries(
        SERIES_START, [wind] * HOURS, [gust] * HOURS, [rain] * HOURS, [0.0] * HOURS, [snow] * HOURS
    )


SKELETON = heatmap.Heatmap(
    step_deg=0.5,
    i_min=0,
    j_min=0,
    rows=20,
    cols=13,
    nodes=np.arange(260, dtype=np.uint16),
    slot_starts=(),
    levels=np.zeros((4, 49, 260), np.uint8),
    values=np.zeros((4, 49, 260), np.int16),
    corridor=shapely.MultiPolygon(),
    unknown_nodes=0,
    partial=False,
    retry_after_s=None,
)


def slots(count: int = 49) -> list[datetime]:
    start = DEPARTURE.replace(minute=0)
    return [start + timedelta(hours=k) for k in range(count)]


# --- AC 4: the corridor and the nodes in it.


def test_every_node_lies_within_30_mi_and_half_a_cell_of_a_route() -> None:
    nodes = corridor_nodes(corridor_area(DENVER_CHICAGO), heatmap.HEATMAP_LATTICE_DEG)

    assert nodes
    for i, j in nodes:
        lat, lon = node_position(i, j)
        half_diagonal = haversine_mi(
            (lon, lat), (lon + 0.25, lat + 0.25 * math.copysign(1, 40 - lat))
        )
        # 0.25 mi: the test measures to the nearest vertex, not the line itself.
        assert distance_to_routes_mi(lat, lon, DENVER_CHICAGO) <= (
            CORRIDOR_HALF_WIDTH_MI + half_diagonal + 0.25
        ), (i, j)


def _east_west_route(lat: float) -> list[tuple[float, float]]:
    # Straight along a parallel, a vertex every 0.01° (polyline's wave would move it).
    return [(-103.0 + k / 100, lat) for k in range(601)]


@pytest.mark.parametrize(
    ("side", "miles", "returned"),
    [
        # A 0.5° cell at 37°N reaches 13.8 mi east-west and 17.3 mi north-south of its
        # node, so its nearest edge is that much closer to the route than the node.
        ("east", 40.0, True),  # edge 26.2 mi from the route
        ("east", 45.0, False),  # edge 31.2 mi
        ("north", 44.9, True),  # edge 27.6 mi
        ("north", 50.0, False),  # edge 32.7 mi
    ],
)
def test_a_node_is_returned_when_its_cell_touches_the_30_mi_corridor(
    side: str, miles: float, returned: bool
) -> None:
    node = (37.0, -100.0)
    if side == "east":  # a north-south route to the node's west
        lon = node[1] - miles / haversine_mi((node[1], node[0]), (node[1] + 1.0, node[0]))
        coords = meridian_route(lon)
    else:  # an east-west route to the node's south
        coords = _east_west_route(node[0] - miles / MILES_PER_DEGREE_LAT)
    assert distance_to_routes_mi(*node, [coords]) == pytest.approx(miles, abs=0.3)

    nodes = {node_position(i, j) for i, j in corridor_nodes(corridor_area([coords]), 0.5)}

    assert (node in nodes) is returned


def test_nodes_come_row_by_row() -> None:
    nodes = corridor_nodes(corridor_area(DENVER_CHICAGO), 0.5)

    assert nodes == sorted(set(nodes))


# --- AC 5: node budget and the coarse lattice.


def test_the_1000_mi_trip_has_at_most_300_nodes_at_half_a_degree() -> None:
    assert 900 <= statistics.mean(map(length_mi, DENVER_CHICAGO)) <= 1100

    nodes = corridor_nodes(corridor_area(DENVER_CHICAGO), 0.5)

    assert len(nodes) <= 300


def test_a_1500_mi_zig_zag_over_the_cap_switches_to_one_degree(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    assert 1450 <= length_mi(ZIGZAG_1500[0]) <= 1550
    assert len(corridor_nodes(corridor_area(ZIGZAG_1500), 0.5)) > HEATMAP_MAX_NODES

    result = build(ZIGZAG_1500, DEPARTURE, LOAD, deadline())

    assert result.step_deg == LATTICE_STEPS[1] == 1.0
    assert len(result.nodes) == len(corridor_nodes(corridor_area(ZIGZAG_1500), 1.0))
    assert len(result.nodes) <= HEATMAP_MAX_NODES


def test_a_cold_corridor_at_the_cap_fits_the_free_minute_at_half_a_degree(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    assert quota.WINDOWS["m"][1] * quota.HEATMAP_THRESHOLD >= HEATMAP_MAX_NODES

    result = build(AT_CAP, DEPARTURE, LOAD, deadline())

    assert result.step_deg == 0.5
    assert len(result.nodes) == HEATMAP_MAX_NODES == 400
    assert not result.partial


def test_coarse_nodes_reuse_the_fine_lattice_cache_keys(respx_mock: respx.MockRouter) -> None:
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)

    build(ZIGZAG_1500, DEPARTURE, LOAD, deadline())

    for call in forecast.calls:
        fields = form(call.request)
        for value in (*fields["latitude"].split(","), *fields["longitude"].split(",")):
            assert float(value) % 0.5 == 0  # every 1° node is a 0.5° node


# --- The weather fetch and the 49 hours.


def test_every_node_is_fetched_once_at_heatmap_priority(respx_mock: respx.MockRouter) -> None:
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)

    with mock.patch.object(quota, "reserve_up_to", wraps=quota.reserve_up_to) as reserve:
        result = build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline())

    asked = [p for call in forecast.calls for p in form(call.request)["latitude"].split(",")]
    assert len(asked) == len(result.nodes)
    assert reserve.call_args_list
    assert all(c.args[1] == quota.HEATMAP_THRESHOLD for c in reserve.call_args_list)


def test_slots_are_the_hours_containing_departure_plus_each_offset(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.post(FORECAST_URL).mock(side_effect=respond)

    result = build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline())

    assert len(result.slot_starts) == 49
    assert result.slot_starts[0] == datetime(2026, 12, 8, 14, tzinfo=UTC)
    assert result.slot_starts[48] == datetime(2026, 12, 10, 14, tzinfo=UTC)
    assert result.levels.shape == result.values.shape == (4, 49, len(result.nodes))


def test_slots_across_a_dst_change_are_consecutive_utc_hours(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    # 01:30 CST on the night clocks spring forward: 03:30 CDT is one hour later, not two.
    departure = datetime(2026, 3, 8, 1, 30, tzinfo=ZoneInfo("America/Chicago"))

    result = build(DENVER_CHICAGO, departure, LOAD, deadline())

    assert result.slot_starts[0] == datetime(2026, 3, 8, 7, tzinfo=UTC)
    assert all(
        later - earlier == timedelta(hours=1)
        for earlier, later in itertools.pairwise(result.slot_starts)
    )


# --- AC 7: the quota guard (ADR-07: the step adapts to the room left this minute).


class _Clock:
    """`time` for the quota guard, 50 s into a minute window."""

    now = 1_765_195_200.0 + 50

    @classmethod
    def time(cls) -> float:
        return cls.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> type[_Clock]:
    monkeypatch.setattr(_Clock, "now", 1_765_195_200.0 + 50)
    monkeypatch.setattr(quota, "time", _Clock)
    return _Clock


def asked(forecast: respx.Route) -> list[tuple[float, float]]:
    points = []
    for call in forecast.calls:
        fields = form(call.request)
        lats, lons = fields["latitude"].split(","), fields["longitude"].split(",")
        points += [(float(lat), float(lon)) for lat, lon in zip(lats, lons, strict=True)]
    return points


@pytest.mark.parametrize(("spent", "step"), [(0, 0.5), (420 - 100, 1.0), (420 - 40, 2.0)])
def test_the_finest_step_whose_cold_nodes_fit_the_minute_is_served(
    respx_mock: respx.MockRouter, clock: type[_Clock], spent: int, step: float
) -> None:
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    assert quota.reserve(spent, 1.0)

    result = build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline())

    assert result.step_deg == step
    assert len(asked(forecast)) == len(result.nodes)
    assert not result.partial and result.retry_after_s is None
    assert result.unknown_nodes == 0


def test_room_held_back_for_the_searchs_checkpoints_makes_the_step_coarser(
    respx_mock: respx.MockRouter, clock: type[_Clock]
) -> None:
    respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    # 236 cold nodes fit the heatmap's 420, but not beside 400 cold checkpoints (540 - 400).
    checkpoints = [(30.0 + k / 100, -80.0) for k in range(400)]

    result = build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline(), checkpoints)

    assert result.step_deg == 1.0
    assert quota.reserve(400, quota.CHECKPOINT_THRESHOLD)  # the checkpoints still fit


def test_cached_or_in_flight_checkpoints_hold_nothing_back(
    respx_mock: respx.MockRouter, clock: type[_Clock], monkeypatch: pytest.MonkeyPatch
) -> None:
    respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    checkpoints = [(30.0 + k / 100, -80.0) for k in range(400)]
    get_series(checkpoints[:100], deadline())  # fetched: cached, 100 calls spent
    for p in checkpoints[100:]:  # in flight: another request is fetching them
        monkeypatch.setitem(weather._inflight, cache_key(*p), (Future(), 0))

    result = build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline(), checkpoints)

    assert result.step_deg == 0.5  # 100 spent + 236 nodes fit the heatmap's 420


def test_without_room_for_the_coarsest_step_the_nearest_nodes_are_fetched(
    respx_mock: respx.MockRouter, clock: type[_Clock]
) -> None:
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    assert quota.reserve(420 - 10, 1.0)  # room for 10 of the 28 nodes at 2°

    result = build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline())

    assert result.step_deg == 2.0
    assert result.partial and result.retry_after_s == 10  # the rest of the minute
    fetched = set(asked(forecast))
    assert len(fetched) == 10 and result.unknown_nodes == len(result.nodes) - 10
    positions = [
        node_position(result.i_min + k // result.cols, result.j_min + k % result.cols, 2.0)
        for k in result.nodes.tolist()
    ]
    distance = {p: distance_to_routes_mi(*p, DENVER_CHICAGO) for p in positions}
    assert max(distance[p] for p in fetched) <= min(
        distance[p] for p in positions if p not in fetched
    )
    unknown = [p not in fetched for p in positions]
    assert (result.levels[:, :, unknown] == UNKNOWN_LEVEL).all()

    clock.now += 10  # a new minute: the refresh fills the map at the finest step
    assert build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline()).step_deg == 0.5


def test_no_room_in_the_minute_raises_with_the_wait(
    respx_mock: respx.MockRouter, clock: type[_Clock]
) -> None:
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    assert quota.reserve(450, 1.0)

    with pytest.raises(UpstreamRateLimited) as raised:
        build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline())

    assert raised.value.upstream == "weather"
    assert raised.value.retry_after_s == 10
    assert not forecast.called


def test_no_room_in_the_hour_raises_with_the_hours_wait(
    respx_mock: respx.MockRouter, clock: type[_Clock]
) -> None:
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    for _ in range(9):  # 4,500 calls in earlier minutes of this hour
        assert quota.reserve(500, 1.0)
        clock.now += 60
    clock.now = 1_765_195_200.0 + 50 * 60 + 50  # an empty minute, 9 min 10 s before the hour

    with pytest.raises(UpstreamRateLimited) as raised:
        build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline())

    assert raised.value.retry_after_s == 550  # the hour's rollover, not the minute's
    assert not forecast.called


def test_room_lost_after_planning_blanks_the_farthest_nodes(
    respx_mock: respx.MockRouter, clock: type[_Clock], monkeypatch: pytest.MonkeyPatch
) -> None:
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    # Another search takes most of the minute between planning and the first chunk.
    granted = iter([60, 0, 0])
    monkeypatch.setattr(quota, "reserve_up_to", lambda *_: next(granted))

    result = build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline())

    assert result.step_deg == 0.5 and result.partial
    assert result.unknown_nodes == len(result.nodes) - 60
    assert result.retry_after_s is not None
    positions = [
        node_position(result.i_min + k // result.cols, result.j_min + k % result.cols)
        for k in result.nodes.tolist()
    ]
    fetched = set(asked(forecast))
    distance = {p: distance_to_routes_mi(*p, DENVER_CHICAGO) for p in positions}
    assert max(distance[p] for p in fetched) <= min(
        distance[p] for p in positions if p not in fetched
    )


def test_a_short_hour_window_answers_503_whatever_the_minute(
    respx_mock: respx.MockRouter, clock: type[_Clock]
) -> None:
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    for spend in (500,) * 6 + (480,):  # 3,480 calls: 20 left under the hour's 3,500 share
        assert quota.reserve(spend, 1.0)
        clock.now += 60
    clock.now = 1_765_195_200.0 + 50 * 60 + 50  # the minute window empty

    with pytest.raises(UpstreamRateLimited) as raised:
        build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline())

    assert raised.value.retry_after_s == 550  # the hour's rollover
    assert not forecast.called


def test_a_short_day_window_answers_503_with_the_wait_capped(
    respx_mock: respx.MockRouter, clock: type[_Clock]
) -> None:
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    for hour in range(2):  # 6,990 calls in earlier hours: 10 left under the day's 7,000 share
        for minute in range(7):
            assert quota.reserve(500 if (hour, minute) != (1, 6) else 490, 1.0)
            clock.now += 60
        clock.now += 3600
    clock.now = 1_765_195_200.0 + 5 * 3600 + 50  # an empty hour and minute, 7 h before 24:00

    with pytest.raises(UpstreamRateLimited) as raised:
        build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline())

    assert raised.value.retry_after_s == RETRY_AFTER_CAP_S  # not the 7 h to the day's end
    assert not forecast.called


def test_two_heatmaps_at_once_fetch_each_node_once(respx_mock: respx.MockRouter) -> None:
    def slow(request: httpx.Request) -> httpx.Response:
        time.sleep(0.3)
        return respond(request)

    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=slow)

    with ThreadPoolExecutor(max_workers=2) as browsers:
        both = [
            browsers.submit(build, DENVER_CHICAGO, DEPARTURE, LOAD, deadline()) for _ in range(2)
        ]
        results = [future.result() for future in both]

    assert len(asked(forecast)) == len(set(asked(forecast))) == len(results[0].nodes) == 236
    assert all(result.unknown_nodes == 0 and not result.partial for result in results)


def test_a_reservation_during_planning_waits_for_the_planning_snapshot(
    respx_mock: respx.MockRouter, clock: type[_Clock], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Another heatmap of the same nodes reserves while this one plans. Its 236 calls must
    # land before the snapshot (nodes in flight: free) or after it (counted as missing,
    # not spent), never between the two reads, or the nodes count as both and the 0.5°
    # step no longer fits the 420 calls.
    respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    fine = [node_position(i, j) for i, j in corridor_nodes(corridor_area(DENVER_CHICAGO), 0.5)]
    started, other_done = threading.Event(), threading.Event()
    real_room = quota.room

    def other_heatmap() -> None:
        get_series(fine, deadline(), weather.Priority.HEATMAP)
        other_done.set()

    def room_while_another_reserves(threshold: float, held_back: int = 0) -> dict[str, float]:
        if not started.is_set():  # the first step's planning snapshot
            started.set()
            threading.Thread(target=other_heatmap, daemon=True).start()
            other_done.wait(timeout=1.0)  # at head it waits on the lock this snapshot holds
        return real_room(threshold, held_back)

    monkeypatch.setattr(quota, "room", room_while_another_reserves)

    result = build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline())

    assert other_done.wait(10)
    assert result.step_deg == 0.5  # the answer when the other heatmap goes first or after
    assert not result.partial and result.unknown_nodes == 0


# --- AC 2, 3 and 8: classification and missing data, at the service level.


@pytest.mark.parametrize(
    ("load", "level"), [(42_000, RiskLevel.NO_TRAVEL), (20_000, RiskLevel.SEVERE)]
)
def test_47_mph_with_the_load_rule(load: int, level: RiskLevel) -> None:
    levels, values = classify_nodes([constant(47.2, rain=0.3, snow=0.6, gust=61.4)], slots(), load)

    assert (levels[0] == level).all()  # overall
    assert (levels[1] == level).all()  # wind
    assert (levels[2] == RiskLevel.HIGH).all()  # rain 0.3 in/hr on its own
    assert (levels[3] == RiskLevel.MODERATE).all()  # snow 0.6 in/hr on its own
    assert (values[:, 0, 0] == [472, 614, 300, 60]).all()


def test_values_stay_inside_their_level_band() -> None:
    # 54.96 mph is Severe: it shows as 54.9, never 55.0 (No Travel).
    levels, values = classify_nodes([constant(54.96)], slots(1), 20_000)

    assert levels[1, 0, 0] == RiskLevel.SEVERE
    assert values[0, 0, 0] == 549


def test_a_failed_node_is_unknown_in_every_layer() -> None:
    levels, values = classify_nodes(
        [constant(10.0), Failure("forecast_unavailable")], slots(), LOAD
    )

    assert (levels[:, :, 1] == UNKNOWN_LEVEL).all()
    assert (values[:, :, 1] == MISSING_VALUE).all()
    assert (levels[:, :, 0] == RiskLevel.LOW).all()


def test_missing_values_are_unknown_not_low() -> None:
    blank = constant(math.nan, rain=math.nan, snow=math.nan, gust=math.nan)

    levels, values = classify_nodes([blank], slots(), LOAD)

    assert (levels == UNKNOWN_LEVEL).all()
    assert (values == MISSING_VALUE).all()


def test_no_travel_rain_with_wind_missing_is_still_no_travel() -> None:
    series = constant(math.nan, rain=1.2, gust=30.0)

    levels, values = classify_nodes([series], slots(1), LOAD)

    assert list(levels[:, 0, 0]) == [RiskLevel.NO_TRAVEL, UNKNOWN_LEVEL, RiskLevel.NO_TRAVEL, 0]
    assert list(values[:, 0, 0]) == [MISSING_VALUE, 300, 1200, 0]  # gust shown, wind not


def test_hours_past_the_series_are_unknown() -> None:
    short = HourlySeries(SERIES_START, *([[10.0] * 60] * 5))  # ends Dec 8 12:00 UTC

    levels, _ = classify_nodes([short], slots(), LOAD)

    assert (levels == UNKNOWN_LEVEL).all()


def test_build_counts_nodes_with_any_unknown_hour(respx_mock: respx.MockRouter) -> None:
    blank_nodes: set[str] = set()

    def answer(request: httpx.Request) -> httpx.Response:
        response = respond(request)
        body = response.json()
        body = body if isinstance(body, list) else [body]
        latitudes = form(request)["latitude"].split(",")
        for k, location in enumerate(body[:3]):
            # One hour inside the 49, at the first three nodes of each request.
            location["hourly"]["wind_speed_10m"][62 + 5] = None
            blank_nodes.add(latitudes[k])
        return httpx.Response(200, json=body if len(body) > 1 else body[0])

    respx_mock.post(FORECAST_URL).mock(side_effect=answer)

    result = build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline())

    assert result.unknown_nodes == 3 * len(respx_mock.calls)


def test_the_classifier_functions_are_the_domain_ones(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    for name in ("classify_wind", "classify_rain", "classify_snow"):
        real = getattr(classify_module, name)
        monkeypatch.setattr(
            classify_module, name, lambda *a, _n=name, _f=real: calls.append(_n) or _f(*a)
        )

    classify_nodes([constant(30.0, rain=0.2, snow=0.7)], slots(1), LOAD)

    assert {"classify_wind", "classify_rain", "classify_snow"} <= set(calls)


def test_corridor_outline_is_a_valid_multipolygon(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(FORECAST_URL).mock(side_effect=respond)

    result = build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline())

    assert result.corridor.geom_type == "MultiPolygon"
    assert result.corridor.is_valid
    west, _, east, _ = result.corridor.bounds
    assert -106.0 < west < -105.0 and -87.5 < east < -86.5


# --- AC 10: classification and encoding stay well inside the request budget.


@pytest.mark.perf
def test_classifying_and_encoding_260_nodes_takes_under_300_ms() -> None:
    series = varied_series(260)
    times = []
    for _ in range(5):
        started = time.perf_counter()
        levels, values = classify_nodes(series, slots(), LOAD)
        body = heatmap_body(replace(SKELETON, levels=levels, values=values), UTC)
        times.append(time.perf_counter() - started)

    assert len(body["levels"]) == len(base64.b64encode(bytes(4 * 49 * 260)))
    assert statistics.median(times) < 0.3, times


# --- AC 6: the largest payload the cap allows (NFR-P8).


def test_a_response_at_the_node_cap_is_at_most_500_kb_gzipped(
    respx_mock: respx.MockRouter,
) -> None:
    # Distinct weather at every node and hour: the payload compresses least.
    respx_mock.post(FORECAST_URL).mock(side_effect=varied)

    result = build(AT_CAP, DEPARTURE, LOAD, deadline())
    raw = json.dumps(heatmap_body(result, UTC), separators=(",", ":")).encode()

    assert result.step_deg == 0.5 and len(result.nodes) == HEATMAP_MAX_NODES
    assert len(gzip.compress(raw)) <= 500 * 1024
