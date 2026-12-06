"""The assessment pipeline: sample → ETA → forecast hour → classify → summarise → rank."""

import copy
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx
from django.core.cache import cache

from tests.clients.open_meteo_data import FORECAST_URL, RECORDED, form, point_count, respond
from tests.domain.routes import straight_route
from truckwx.domain.recommend import State
from truckwx.domain.risk import RiskLevel, UnknownReason
from truckwx.domain.thresholds import DEFAULT_INTERVAL_MI
from truckwx.services import quota
from truckwx.services.assessment import assess
from truckwx.services.deadline import Deadline, SearchDeadlineExceeded
from truckwx.services.weather import get_series

DEPARTURE = datetime(2026, 12, 8, 14, tzinfo=UTC)  # the recordings cover Dec 6-13
TZ = ZoneInfo("America/Chicago")
LOAD = 42_000


def a_route(route_id: str = "A", length_mi: float = 612.0, lon: float = -100.0) -> dict[str, Any]:
    coords, cum_s = straight_route(length_mi, vertices=round(length_mi * 2) + 1, lon=lon)
    return {
        "id": route_id,
        "coordinates": coords,
        "cum_s": cum_s,
        "length_mi": length_mi,
        "duration_s": cum_s[-1],
    }


def deadline() -> Deadline:
    return Deadline(clock=lambda: 0.0)


def run(
    routes: list[dict[str, Any]], load: int = LOAD, interval: int = DEFAULT_INTERVAL_MI
) -> Any:  # noqa: ANN401
    return assess(routes, DEPARTURE, TZ, load, interval, deadline())


def test_a_612_mi_route_has_26_checkpoints_with_etas_to_the_arrival(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    route = a_route()

    (result,) = run([route]).routes

    assert len(result.checkpoints) == 26
    etas = [c.eta for c in result.checkpoints]
    assert etas == sorted(etas)
    assert etas[0] == DEPARTURE
    assert etas[-1] == DEPARTURE + timedelta(seconds=route["duration_s"])
    assert result.summary.duration_s == route["duration_s"]  # passed through to the ranking


def test_points_shared_by_routes_are_fetched_once(respx_mock: respx.MockRouter) -> None:
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)

    # Two routes on the same meridian: B is A plus 100 mi, so A's 25 marks are all on B.
    result = run([a_route("A", 600.0), a_route("B", 700.0)])

    assert [len(r.checkpoints) for r in result.routes] == [25, 29]
    assert sum(point_count(call.request) for call in forecast.calls) == 29


def test_load_changes_the_level_and_not_the_weather(respx_mock: respx.MockRouter) -> None:
    def gale(request: httpx.Request) -> httpx.Response:
        body = respond(request).json()
        for location in body if isinstance(body, list) else [body]:
            location["hourly"]["wind_speed_10m"] = [47.0] * len(location["hourly"]["time"])
        return httpx.Response(200, json=body)

    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=gale)
    heavy = run([a_route()], load=LOAD).routes[0]
    calls = forecast.call_count
    light = run([a_route()], load=20_000).routes[0]

    assert {r.level for r in heavy.risks} == {RiskLevel.NO_TRAVEL}
    assert all(r.load_escalated for r in heavy.risks)
    assert {r.level for r in light.risks} == {RiskLevel.SEVERE}
    assert forecast.call_count == calls  # the second scoring came from the cache


def test_a_failed_chunk_makes_only_its_checkpoints_unknown(
    respx_mock: respx.MockRouter,
) -> None:
    route = a_route()
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    marks = run([route]).routes[0].checkpoints
    failing = {(round(c.lat, 2), round(c.lon, 2)) for c in marks[10:13]}
    # Warm every point but three, so those three go out in a chunk of their own.
    cache.clear()
    get_series([(c.lat, c.lon) for c in marks[:10] + marks[13:]], deadline())
    forecast.mock(return_value=httpx.Response(503))

    result = run([route]).routes[0]

    unknown = [c for c, r in zip(result.checkpoints, result.risks, strict=True) if r.level is None]
    assert {(round(c.lat, 2), round(c.lon, 2)) for c in unknown} == failing
    assert all(r.unknown_reason is UnknownReason.FORECAST_UNAVAILABLE for r in result.risks[10:13])
    assert result.summary.unknown_mi == pytest.approx(75.0)


def test_every_weather_failure_withholds_the_recommendation(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.post(FORECAST_URL).mock(return_value=httpx.Response(500))

    result = run([a_route("A"), a_route("B", 650.0, lon=-99.0)])

    assert result.recommendation.state is State.WITHHELD
    assert all(r.level is None for route in result.routes for r in route.risks)
    assert result.explanation.headline.startswith("Weather unavailable")


def test_our_quota_guard_makes_checkpoints_unknown_not_an_error(
    respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    monkeypatch.setattr(quota, "reserve", lambda calls, threshold: False)

    result = run([a_route()]).routes[0]

    assert forecast.call_count == 0
    assert {r.unknown_reason for r in result.risks} == {UnknownReason.FORECAST_UNAVAILABLE}


def test_an_eta_past_the_series_is_beyond_forecast_range(respx_mock: respx.MockRouter) -> None:
    def short(request: httpx.Request) -> httpx.Response:
        # Only the hours up to 18:00 UTC on the departure day.
        hours = int((DEPARTURE.timestamp() - RECORDED[0]["hourly"]["time"][0]) // 3600) + 5
        body = [copy.deepcopy(RECORDED[0]) for _ in range(point_count(request))]
        for location in body:
            for name, values in location["hourly"].items():
                location["hourly"][name] = values[:hours]
        return httpx.Response(200, json=body if len(body) > 1 else body[0])

    respx_mock.post(FORECAST_URL).mock(side_effect=short)

    result = run([a_route()]).routes[0]

    reasons = [r.unknown_reason for r in result.risks]
    # Driving at 60 mph: the slot after 18:00 needs the 19:00 value, which is missing.
    known = 4 * 60 // DEFAULT_INTERVAL_MI + 1
    assert reasons[:known] == [None] * known
    assert set(reasons[10:]) == {UnknownReason.BEYOND_FORECAST_RANGE}


class SlowClock:
    """A monotonic clock that a slow upstream moves past the search deadline."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def stall(self, request: httpx.Request) -> httpx.Response:
        self.now += 26.0  # the answer never comes back within the deadline
        raise httpx.ReadTimeout("no answer", request=request)


def test_a_slow_upstream_past_the_deadline_is_raised(respx_mock: respx.MockRouter) -> None:
    clock = SlowClock()
    respx_mock.post(FORECAST_URL).mock(side_effect=clock.stall)

    with pytest.raises(SearchDeadlineExceeded):
        assess([a_route()], DEPARTURE, TZ, LOAD, DEFAULT_INTERVAL_MI, Deadline(clock=clock))


def test_the_form_asks_for_each_checkpoint(respx_mock: respx.MockRouter) -> None:
    forecast = respx_mock.post(FORECAST_URL).mock(side_effect=respond)

    run([a_route(length_mi=50.0)])

    (call,) = forecast.calls
    assert form(call.request)["latitude"].count(",") == 2  # miles 0, 25 and 50
