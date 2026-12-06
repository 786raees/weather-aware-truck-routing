import math
from collections.abc import Callable
from typing import Any

import pytest
import respx
from django.test import override_settings

from tests.clients.open_meteo_data import (
    DEEPLY_NESTED,
    FORECAST_URL,
    RECORDED,
    form,
    load,
    locations,
    respond,
)
from truckwx.clients import open_meteo
from truckwx.clients.errors import UpstreamBadResponse
from truckwx.services.deadline import Deadline

POINTS = [(32.78, -96.8), (39.74, -104.98), (41.88, -87.63)]


def fetch(points: list[tuple[float, float]] = POINTS) -> list[Any]:
    return open_meteo.fetch_hourly(points, Deadline(25, clock=lambda: 0.0))


def test_request_shape(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    fetch()
    assert route.call_count == 1
    request = route.calls.last.request
    assert request.headers["content-type"] == "application/x-www-form-urlencoded"
    assert form(request) == {
        "latitude": "32.78,39.74,41.88",
        "longitude": "-96.8,-104.98,-87.63",
        "hourly": "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timeformat": "unixtime",
        "timezone": "GMT",
        "forecast_days": "8",
    }


def test_recorded_response_becomes_one_series_per_point(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    series = fetch()
    assert len(series) == 3
    for got, recorded in zip(series, RECORDED, strict=True):
        hourly = recorded["hourly"]
        assert got.start_epoch == hourly["time"][0]
        assert len(got.wind_mph) == 8 * 24
        # float32 storage: values match the response to float32 precision.
        assert list(got.wind_mph) == pytest.approx(hourly["wind_speed_10m"], rel=1e-6)
        assert list(got.gust_mph) == pytest.approx(hourly["wind_gusts_10m"], rel=1e-6)
        assert list(got.rain_in_hr) == pytest.approx(hourly["rain"], rel=1e-6)
        assert list(got.showers_in_hr) == pytest.approx(hourly["showers"], rel=1e-6)
        assert list(got.snowfall_in_hr) == pytest.approx(hourly["snowfall"], rel=1e-6)


def test_one_point_answer_is_a_bare_object(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(FORECAST_URL).respond(200, json=load("one_point.json"))
    (series,) = fetch([(39.74, -104.98)])
    assert len(series.wind_mph) == 8 * 24


@pytest.mark.parametrize(
    ("field", "unit"),
    [("wind_speed_10m", "km/h"), ("wind_gusts_10m", "m/s"), ("rain", "mm"), ("snowfall", "cm")],
)
def test_unexpected_units_are_a_bad_response(
    respx_mock: respx.MockRouter, field: str, unit: str
) -> None:
    body = locations(3)
    body[1]["hourly_units"][field] = unit
    respx_mock.post(FORECAST_URL).respond(200, json=body)
    with pytest.raises(UpstreamBadResponse, match=field):
        fetch()


def test_plain_mph_label_is_accepted(respx_mock: respx.MockRouter) -> None:
    body = locations(3)
    for location in body:
        location["hourly_units"]["wind_speed_10m"] = "mph"
    respx_mock.post(FORECAST_URL).respond(200, json=body)
    assert len(fetch()) == 3


@pytest.mark.parametrize("bad", [None, -0.1, "1.2", True, 10**309, 1e39])
@pytest.mark.parametrize(
    ("field", "attr"),
    [
        ("wind_speed_10m", "wind_mph"),
        ("wind_gusts_10m", "gust_mph"),
        ("rain", "rain_in_hr"),
        ("showers", "showers_in_hr"),
        ("snowfall", "snowfall_in_hr"),
    ],
)
def test_null_negative_or_non_numeric_values_become_missing(
    respx_mock: respx.MockRouter, bad: object, field: str, attr: str
) -> None:
    body = locations(3)
    body[0]["hourly"][field][5] = bad
    respx_mock.post(FORECAST_URL).respond(200, json=body)
    values = getattr(fetch()[0], attr)
    assert math.isnan(values[5])
    assert not math.isnan(values[4])


def test_paid_key_switches_host_and_sends_it(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.post("https://customer-api.open-meteo.com/v1/forecast").mock(
        side_effect=respond
    )
    with override_settings(OPEN_METEO_API_KEY="x"):
        fetch()
    assert form(route.calls.last.request)["apikey"] == "x"


def test_no_key_uses_the_free_host_without_apikey(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.post(FORECAST_URL).mock(side_effect=respond)
    fetch()
    assert "apikey" not in form(route.calls.last.request)


@pytest.mark.parametrize("count", [0, 101])
def test_point_count_outside_one_call_is_refused(count: int) -> None:
    with pytest.raises(ValueError, match="1 to 100 points"):
        fetch([(40.0, -100.0)] * count)


def test_error_status_is_a_bad_response(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(FORECAST_URL).respond(400, json={"error": True, "reason": "bad latitude"})
    with pytest.raises(UpstreamBadResponse, match="400"):
        fetch()


def _gap_in_hours(body: list[dict[str, Any]]) -> None:
    body[2]["hourly"]["time"][10] += 60


def _drop_hour(body: list[dict[str, Any]]) -> None:
    body[0]["hourly"]["rain"].pop()


def _drop_variable(body: list[dict[str, Any]]) -> None:
    del body[1]["hourly"]["snowfall"]


@pytest.mark.parametrize(
    "corrupt",
    [
        _gap_in_hours,
        _drop_hour,
        _drop_variable,
        lambda body: body.pop(),
        lambda body: DEEPLY_NESTED,
    ],
    ids=["hour gap", "short variable", "missing variable", "too few locations", "deep nesting"],
)
def test_malformed_forecast_is_a_bad_response(
    respx_mock: respx.MockRouter, corrupt: Callable[[list[dict[str, Any]]], object]
) -> None:
    body = locations(3)
    raw = corrupt(body)  # a string replaces the whole body
    if isinstance(raw, str):
        respx_mock.post(FORECAST_URL).respond(200, text=raw)
    else:
        respx_mock.post(FORECAST_URL).respond(200, json=body)
    with pytest.raises(UpstreamBadResponse):
        fetch()


@pytest.mark.parametrize("units", [None, "mph", ["mph"], 1])
def test_units_block_that_is_not_an_object_is_a_bad_response(
    respx_mock: respx.MockRouter, units: object
) -> None:
    body = locations(3)
    body[2]["hourly_units"] = units
    respx_mock.post(FORECAST_URL).respond(200, json=body)
    with pytest.raises(UpstreamBadResponse, match="hourly_units"):
        fetch()


def test_non_json_body_is_a_bad_response(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(FORECAST_URL).respond(200, text="<html>maintenance</html>")
    with pytest.raises(UpstreamBadResponse):
        fetch()


def test_probe_prints_eight_days_of_hours(
    respx_mock: respx.MockRouter, capsys: pytest.CaptureFixture[str]
) -> None:
    respx_mock.post(FORECAST_URL).respond(200, json=load("one_point.json"))
    open_meteo._probe(39.74, -104.98)
    lines = capsys.readouterr().out.splitlines()
    assert "wind mph" in lines[0]
    assert "snowfall inch" in lines[0]
    assert len(lines) == 1 + 8 * 24


def test_fixture_is_a_real_response_in_the_requested_units() -> None:
    assert RECORDED[0]["hourly_units"] == {
        "time": "unixtime",
        "wind_speed_10m": "mp/h",
        "wind_gusts_10m": "mp/h",
        "rain": "inch",
        "showers": "inch",
        "snowfall": "inch",
    }
