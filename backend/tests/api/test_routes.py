import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import pytest
import respx
from django.test import Client
from pytest_django.fixtures import Settings

from tests.api.error_shape import assert_error
from tests.clients.tomtom_data import (
    BASE_URL,
    EAST,
    FAST_S,
    KEY,
    NO_ROUTE_BODY,
    STRAIGHT,
    URL_PATTERN,
    WEST,
    body,
    route,
)
from tests.domain.routes import MILES_PER_DEGREE_LAT
from tests.drip_server import HEADERS_FOREVER, drip_server
from truckwx.services import routes

URL = "/api/v1/routes"
DALLAS = {"lat": 32.7763, "lon": -96.7969, "label": "Dallas, TX"}
DENVER = {"lat": 39.7392, "lon": -104.9849, "label": "Denver, CO"}
THREE_ROUTES = body(
    route(STRAIGHT, FAST_S, roads=(("US-287 N", 0, 400), ("I-25 N", 400, 1000))),
    route(EAST, FAST_S * 1.1),
    route(WEST, FAST_S * 1.2),
)


@pytest.fixture(autouse=True)
def _key(settings: Settings) -> None:
    settings.TOMTOM_API_KEY = KEY
    settings.TOMTOM_BASE_URL = BASE_URL


def every(upstream: httpx.Response | Exception) -> Callable[[httpx.Request], httpx.Response]:
    """Answer every TomTom call (route A, the alternatives and the via points) the same way."""

    def answer(request: httpx.Request) -> httpx.Response:
        if isinstance(upstream, Exception):
            raise upstream
        return upstream

    return answer


def post(client: Client, data: Any, **extra: Any) -> Any:  # noqa: ANN401
    return client.post(URL, data, content_type="application/json", **extra)


def trip(origin: dict[str, Any] = DALLAS, destination: dict[str, Any] = DENVER) -> dict[str, Any]:
    return {"origin": origin, "destination": destination}


def test_three_routes_with_profile_and_attribution(
    client: Client, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(url__regex=URL_PATTERN).respond(200, json=THREE_ROUTES)

    response = post(client, trip())

    assert response.status_code == 200
    result = response.json()
    assert set(result) == {"routes", "notice", "profile", "attribution"}
    assert [r["id"] for r in result["routes"]] == ["A", "B", "C"]
    durations = [r["duration_s"] for r in result["routes"]]
    assert durations == sorted(durations)
    assert result["routes"][0]["roads"] == ["US-287 N", "I-25 N"]
    for r in result["routes"]:
        assert len(r["cum_s"]) == len(r["coordinates"])
        assert all(a <= b for a, b in zip(r["cum_s"], r["cum_s"][1:], strict=False))
        assert all(round(v, 5) == v for point in r["coordinates"] for v in point)
    assert result["notice"] is None
    assert result["profile"] == {"mode": "truck", "gross_weight_lb": 80000}
    assert result["attribution"] == "Routing © TomTom"


def test_server_time_is_reported_for_nfr_p3(client: Client, respx_mock: respx.MockRouter) -> None:
    respx_mock.get(url__regex=URL_PATTERN).respond(200, json=THREE_ROUTES)

    response = post(client, trip())

    name, duration = response["Server-Timing"].split(";dur=")
    assert name == "app"
    assert 0 <= int(duration) < 60_000


def test_fewer_routes_notice_reaches_the_client(
    client: Client, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(url__regex=URL_PATTERN).respond(200, json=body(route(STRAIGHT, FAST_S)))

    result = post(client, trip()).json()

    assert len(result["routes"]) == 1
    assert result["notice"] == {
        "code": "fewer_routes",
        "message": "Only 1 distinct route exists between these places.",
    }


def _north_of_dallas(miles: float) -> dict[str, Any]:
    return {"lat": DALLAS["lat"] + miles / MILES_PER_DEGREE_LAT, "lon": DALLAS["lon"]}


def test_places_half_a_mile_apart_are_the_same_place(
    client: Client, respx_mock: respx.MockRouter
) -> None:
    call = respx_mock.get(url__regex=URL_PATTERN)

    error = assert_error(post(client, trip(DALLAS, _north_of_dallas(0.5))), 400, "same_place")

    assert error["message"] == "Origin and destination are the same place."
    assert call.call_count == 0


def test_places_one_and_a_half_miles_apart_are_routed(
    client: Client, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(url__regex=URL_PATTERN).respond(200, json=THREE_ROUTES)

    assert post(client, trip(DALLAS, _north_of_dallas(1.5))).status_code == 200


@pytest.mark.parametrize(
    ("origin", "field"),
    [
        ({"lat": 21.3069, "lon": -157.8583}, "lat"),  # Honolulu: south and west of the box
        ({"lat": 61.2181, "lon": -96.0}, "lat"),  # north of the box
        ({"lat": 32.0, "lon": -60.0}, "lon"),  # east of the box, in the Atlantic
        ({"lat": 32.0, "lon": -130.0}, "lon"),  # west of the box, in the Pacific
    ],
)
def test_origin_outside_the_lower_48_is_invalid(
    client: Client, origin: dict[str, Any], field: str
) -> None:
    error = assert_error(post(client, trip(origin)), 400, "invalid_input")

    assert error["details"]["fields"]["origin"][field] == [
        "Must be in the contiguous United States."
    ]


@pytest.mark.parametrize(
    ("data", "fields"),
    [
        ({}, {"origin", "destination"}),
        ({"origin": DALLAS}, {"destination"}),
        (trip({"lat": "north", "lon": -96.8}), {"origin"}),
        (trip({"lat": 32.7}), {"origin"}),
        (trip(DALLAS, {**DENVER, "label": "x" * 201}), {"destination"}),
        ([1, 2], {"non_field_errors"}),
    ],
)
def test_malformed_requests_name_their_fields(
    client: Client, data: object, fields: set[str]
) -> None:
    error = assert_error(post(client, data), 400, "invalid_input")

    assert set(error["details"]["fields"]) == fields


@pytest.mark.parametrize("lat", ["39.0", True])
def test_coordinates_must_be_json_numbers(client: Client, lat: object) -> None:
    error = assert_error(post(client, trip({"lat": lat, "lon": -96.8})), 400, "invalid_input")

    assert error["details"]["fields"]["origin"]["lat"] == ["Must be a number."]


def test_label_is_optional(client: Client, respx_mock: respx.MockRouter) -> None:
    respx_mock.get(url__regex=URL_PATTERN).respond(200, json=THREE_ROUTES)
    origin = {"lat": DALLAS["lat"], "lon": DALLAS["lon"]}

    assert post(client, trip(origin)).status_code == 200


def test_invalid_json_is_invalid_input(client: Client) -> None:
    response = client.post(URL, "{", content_type="application/json")

    assert_error(response, 400, "parse_error")


def test_get_is_not_allowed(client: Client) -> None:
    assert_error(client.get(URL), 405, "method_not_allowed")


def test_no_route_is_422_with_its_message(client: Client, respx_mock: respx.MockRouter) -> None:
    respx_mock.get(url__regex=URL_PATTERN).respond(400, json=NO_ROUTE_BODY)

    error = assert_error(post(client, trip()), 422, "no_route")

    assert error["message"] == "No drivable route between these places."


UPSTREAM_FAILURES = [
    (httpx.ReadTimeout("slow"), 504, "upstream_timeout"),
    (httpx.ConnectTimeout("slow"), 504, "upstream_timeout"),
    (httpx.Response(500), 502, "upstream_unavailable"),
    (httpx.Response(503), 502, "upstream_unavailable"),
    (httpx.ConnectError("refused"), 502, "upstream_unavailable"),
    (
        httpx.Response(403, json={"detailedError": {"code": "FORBIDDEN"}}),
        502,
        "upstream_unavailable",
    ),
    (httpx.Response(429, headers={"Retry-After": "30"}), 503, "upstream_quota_exhausted"),
]


@pytest.mark.parametrize(("upstream", "status", "code"), UPSTREAM_FAILURES)
def test_upstream_failures_map_to_the_error_rows(
    client: Client,
    respx_mock: respx.MockRouter,
    upstream: httpx.Response | Exception,
    status: int,
    code: str,
) -> None:
    call = respx_mock.get(url__regex=URL_PATTERN).mock(side_effect=every(upstream))

    error = assert_error(post(client, trip()), status, code)

    assert error["details"]["upstream"] == "routing"
    assert call.call_count <= 5  # HTTP requests, the client's retries included (NFR-R5)


def test_routing_timeout_says_the_route_service_is_unavailable(
    client: Client, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(url__regex=URL_PATTERN).mock(side_effect=httpx.ReadTimeout("slow"))

    error = assert_error(post(client, trip()), 504, "upstream_timeout")

    assert error["message"] == "Route service is unavailable. Try again."  # FR-24 wording


def test_a_route_service_that_never_answers_is_a_routing_timeout_at_the_cap(
    client: Client, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The calls still dripping are left behind, as in production, not joined.
    monkeypatch.setattr(routes, "ThreadPoolExecutor", ThreadPoolExecutor)
    with drip_server(*HEADERS_FOREVER) as url:
        settings.TOMTOM_BASE_URL = url
        start = time.monotonic()
        response = post(client, trip())
        elapsed = time.monotonic() - start

    error = assert_error(response, 504, "upstream_timeout")
    assert error["details"] == {"upstream": "routing"}
    assert routes.ROUTES_GRACE_CAP_S <= elapsed < 6  # never the 25 s search deadline


def test_main_calls_hanging_and_via_calls_failing_is_a_routing_timeout_at_the_cap(
    client: Client, respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(routes, "ThreadPoolExecutor", ThreadPoolExecutor)
    release = threading.Event()

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.split("/")[4].count(":") == 1:  # route A and the alternatives
            release.wait(30)
            return httpx.Response(200, json=THREE_ROUTES)
        return httpx.Response(503)  # both via-points

    respx_mock.get(url__regex=URL_PATTERN).mock(side_effect=answer)
    try:
        start = time.monotonic()
        response = post(client, trip())
        elapsed = time.monotonic() - start
    finally:
        release.set()  # let the hanging calls end with the test

    error = assert_error(response, 504, "upstream_timeout")
    assert error["details"] == {"upstream": "routing"}  # not the via calls' 502
    assert routes.ROUTES_GRACE_CAP_S <= elapsed < 6


def test_upstream_rate_limit_tells_the_client_when_to_retry(
    client: Client, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(url__regex=URL_PATTERN).respond(429, headers={"Retry-After": "30"})

    response = post(client, trip())

    error = assert_error(response, 503, "upstream_quota_exhausted")
    assert error["details"] == {"upstream": "routing", "retry_after_s": 30}
    assert response["Retry-After"] == "30"


def test_identical_requests_each_call_tomtom(client: Client, respx_mock: respx.MockRouter) -> None:
    call = respx_mock.get(url__regex=URL_PATTERN).respond(200, json=THREE_ROUTES)

    first = post(client, trip()).json()
    per_search = call.call_count
    second = post(client, trip()).json()

    # No routing cache (NFR-R2, rule.md §8): the second search calls TomTom just as often.
    # Each makes route A's call, the alternatives call and two via-point calls (ADR-13).
    assert per_search == 4
    assert call.call_count == 2 * per_search
    assert first == second


@pytest.mark.parametrize(
    "upstream",
    [
        httpx.Response(200, json=THREE_ROUTES),
        httpx.Response(400, json=NO_ROUTE_BODY),
        httpx.Response(500),
        httpx.Response(403, json={"detailedError": {"code": "FORBIDDEN"}}),
        httpx.Response(429),
        httpx.ReadTimeout("slow"),
        httpx.ConnectError("refused"),
    ],
)
def test_the_key_never_appears_in_a_response_or_a_log_line(
    client: Client,
    respx_mock: respx.MockRouter,
    caplog: pytest.LogCaptureFixture,
    upstream: httpx.Response | Exception,
) -> None:
    respx_mock.get(url__regex=URL_PATTERN).mock(side_effect=every(upstream))
    caplog.set_level(logging.DEBUG)

    response = post(client, trip())

    assert KEY.encode() not in response.content
    assert all(KEY not in value for value in response.headers.values())
    assert KEY not in caplog.text


def test_request_31_from_one_ip_is_rate_limited(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The view is wired to the routes throttle; the routing itself is not under test here.
    monkeypatch.setattr(routes, "find_routes", lambda *args: {"routes": [], "notice": None})
    for _ in range(30):
        assert post(client, trip(), HTTP_X_FORWARDED_FOR="203.0.113.7").status_code == 200

    assert_error(post(client, trip(), HTTP_X_FORWARDED_FOR="203.0.113.7"), 429, "rate_limited")
