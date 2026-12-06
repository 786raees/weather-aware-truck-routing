"""The heatmap service: corridor, lattice nodes, 49 hours x 4 layers (ARCHITECTURE §3.5, §4)."""

import base64
import gzip
import itertools
import json
import math
import random
import statistics
import time
from array import array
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
from truckwx.domain import classify as classify_module
from truckwx.domain.forecast import HourlySeries
from truckwx.domain.geometry import haversine_mi
from truckwx.domain.lattice import node_position
from truckwx.domain.risk import RiskLevel
from truckwx.domain.thresholds import CORRIDOR_HALF_WIDTH_MI
from truckwx.services import heatmap, quota
from truckwx.services.deadline import Deadline
from truckwx.services.heatmap import (
    COARSE_STEP_DEG,
    HEATMAP_MAX_NODES,
    MISSING_VALUE,
    UNKNOWN_LEVEL,
    build,
    classify_nodes,
    corridor_area,
    corridor_nodes,
)
from truckwx.services.weather import Failure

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


# Three 1,500 mi routes 1.8° apart: just under the node cap, so the fine lattice is kept.
WIDE_1500 = [_due_east(33.0), _due_east(34.8), _due_east(36.6)]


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


def test_a_node_45_mi_from_every_route_is_not_returned() -> None:
    node = (37.0, -100.0)
    lon = node[1] - 45.0 / haversine_mi((node[1], node[0]), (node[1] + 1.0, node[0]))
    coords = meridian_route(lon)
    assert distance_to_routes_mi(*node, [coords]) == pytest.approx(45.0, abs=0.3)

    nodes = {node_position(i, j) for i, j in corridor_nodes(corridor_area([coords]), 0.5)}

    assert node not in nodes
    assert (37.0, -100.5) in nodes  # the neighbour about 17 mi away is


def test_a_node_whose_cell_reaches_the_corridor_is_returned() -> None:
    # The node is 40 mi away, but its cell's west edge is about 26 mi from the route.
    node = (37.0, -100.0)
    lon = node[1] - 40.0 / haversine_mi((node[1], node[0]), (node[1] + 1.0, node[0]))

    nodes = {
        node_position(i, j) for i, j in corridor_nodes(corridor_area([meridian_route(lon)]), 0.5)
    }

    assert node in nodes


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

    assert result.step_deg == COARSE_STEP_DEG == 1.0
    assert len(result.nodes) == len(corridor_nodes(corridor_area(ZIGZAG_1500), 1.0))
    assert len(result.nodes) <= HEATMAP_MAX_NODES


@pytest.fixture
def paid_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """No per-minute cap: over 420 cold nodes the free tier answers 503 first (§4.1)."""
    monkeypatch.setattr(quota, "reserve", lambda calls, threshold: True)


@pytest.mark.usefixtures("paid_key")
def test_a_trip_at_the_cap_keeps_half_a_degree(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(FORECAST_URL).mock(side_effect=respond)

    result = build(WIDE_1500, DEPARTURE, LOAD, deadline())

    assert result.step_deg == 0.5
    assert 400 < len(result.nodes) <= HEATMAP_MAX_NODES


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

    with mock.patch.object(quota, "reserve", wraps=quota.reserve) as reserve:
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


# --- AC 7: the quota guard.


def test_a_refused_quota_raises_with_the_wait(
    respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)

    class Clock:
        @staticmethod
        def time() -> float:
            return 1_765_195_200.0 + 50  # 50 s into a minute window

    monkeypatch.setattr(quota, "time", Clock)
    assert quota.reserve(450, 1.0)

    with pytest.raises(UpstreamRateLimited) as raised:
        build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline())

    assert raised.value.upstream == "weather"
    assert raised.value.retry_after_s == 10
    assert not forecast.called


def test_a_partly_refused_heatmap_still_raises_and_caches_what_it_got(
    respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    nodes = len(corridor_nodes(corridor_area(DENVER_CHICAGO), 0.5))
    # Room for exactly one 100-node chunk under the heatmap's 70% of the minute.
    monkeypatch.setattr(quota, "time", type("Clock", (), {"time": staticmethod(lambda: 6e8)}))
    assert quota.reserve(420 - 100, 1.0)
    assert nodes > 100

    with pytest.raises(UpstreamRateLimited):
        build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline())
    assert forecast.call_count == 1

    monkeypatch.setattr(quota, "time", type("Clock", (), {"time": staticmethod(lambda: 6e8 + 60)}))
    result = build(DENVER_CHICAGO, DEPARTURE, LOAD, deadline())
    asked = sum(len(form(c.request)["latitude"].split(",")) for c in forecast.calls)
    assert asked == nodes == len(result.nodes)  # the retry fetched only what was missing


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


@pytest.mark.usefixtures("paid_key")
def test_a_450_node_response_is_at_most_500_kb_gzipped(respx_mock: respx.MockRouter) -> None:
    # Distinct weather at every node and hour: the payload compresses least.
    respx_mock.post(FORECAST_URL).mock(side_effect=varied)

    result = build(WIDE_1500, DEPARTURE, LOAD, deadline())
    raw = json.dumps(heatmap_body(result, UTC), separators=(",", ":")).encode()

    assert result.step_deg == 0.5 and 440 <= len(result.nodes) <= HEATMAP_MAX_NODES
    assert len(gzip.compress(raw)) <= 500 * 1024
