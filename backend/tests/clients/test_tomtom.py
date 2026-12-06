import logging
import time
from collections.abc import Callable

import httpx
import pytest
import respx
from pytest_django.fixtures import Settings

from tests.clients.tomtom_data import (
    BASE_URL,
    KEY,
    NO_ROUTE_BODY,
    STRAIGHT,
    URL_PATTERN,
    body,
    route,
)
from tests.drip_server import BODY_FOREVER, HEADERS_FOREVER, drip_server
from truckwx.clients import tomtom
from truckwx.clients.errors import (
    NoRouteFound,
    UpstreamBadResponse,
    UpstreamRateLimited,
    UpstreamTimeout,
    UpstreamUnavailable,
)
from truckwx.clients.tomtom import RouteCandidate
from truckwx.domain.units import METERS_PER_MILE
from truckwx.services.deadline import Deadline, SearchDeadlineExceeded

DALLAS = (-96.7969, 32.7763)
DENVER = (-104.9849, 39.7392)
VIA = (-100.5, 36.5)


@pytest.fixture(autouse=True)
def _key(settings: Settings) -> None:
    settings.TOMTOM_API_KEY = KEY
    settings.TOMTOM_BASE_URL = BASE_URL


def calculate(
    waypoints: list[tuple[float, float]] | None = None, alternatives: int = 2
) -> list[RouteCandidate]:
    return tomtom.calculate(
        waypoints or [DALLAS, DENVER], alternatives, Deadline(25, clock=lambda: 0.0)
    )


def answer(respx_mock: respx.MockRouter, *routes: dict[str, object]) -> respx.Route:
    return respx_mock.get(url__regex=URL_PATTERN).respond(200, json=body(*routes))


def test_request_asks_for_an_80000_lb_truck_and_three_routes(
    respx_mock: respx.MockRouter,
) -> None:
    call = answer(respx_mock, route(STRAIGHT, 30_000))

    calculate()

    request = call.calls.last.request
    assert request.url.path == (
        "/routing/1/calculateRoute/32.7763,-96.7969:39.7392,-104.9849/json"
    )
    assert sorted(request.url.params.multi_items()) == sorted(
        [
            *{
                "travelMode": "truck",
                "vehicleCommercial": "true",
                "vehicleWeight": "36287",  # 80,000 lb
                "vehicleLength": "21.95",
                "vehicleWidth": "2.59",
                "vehicleHeight": "4.11",
                "maxAlternatives": "2",
                "traffic": "false",
                "routeRepresentation": "polyline",
                "extendedRouteRepresentation": "travelTime",
                "computeTravelTimeFor": "none",
                "key": KEY,
            }.items(),
            ("avoid", "borderCrossings"),  # never through Mexico or Canada (A-08)
            ("avoid", "ferries"),  # a truck route is driven
            ("sectionType", "importantRoadStretch"),
            ("sectionType", "country"),
            ("sectionType", "ferry"),
        ]
    )


def test_truck_weight_is_the_80000_lb_gross_profile_in_kg() -> None:
    assert tomtom.TRUCK_GROSS_KG == round(80_000 * 0.45359237) == 36287


def test_via_point_request_lists_three_locations_and_no_alternatives(
    respx_mock: respx.MockRouter,
) -> None:
    call = answer(respx_mock, route(STRAIGHT, 30_000))

    calculate([DALLAS, VIA, DENVER], alternatives=0)

    request = call.calls.last.request
    assert request.url.path == (
        "/routing/1/calculateRoute/32.7763,-96.7969:36.5,-100.5:39.7392,-104.9849/json"
    )
    assert request.url.params["maxAlternatives"] == "0"
    assert request.url.params.get_list("avoid") == ["borderCrossings", "ferries"]


def test_routes_parse_to_internal_units_in_provider_order(respx_mock: respx.MockRouter) -> None:
    answer(
        respx_mock,
        route(STRAIGHT, 30_000, length_m=804_672),
        route(STRAIGHT[:500], 15_000),
    )

    first, second = calculate()

    assert first.coords == STRAIGHT
    assert first.coords[0] == (-100.0, 33.0)  # (lon, lat), the GeoJSON order
    assert first.length_mi == pytest.approx(500.0)  # 804,672 m
    assert first.duration_s == 30_000.0
    assert len(first.cum_s) == len(first.coords)
    assert second.duration_s == 15_000.0


def test_time_between_sparse_progress_entries_follows_distance(
    respx_mock: respx.MockRouter,
) -> None:
    # Progress only at the ends: every vertex between gets its share of the time by miles.
    answer(respx_mock, route(STRAIGHT, 30_000, progress_every=10_000))

    (candidate,) = calculate()

    assert candidate.cum_s[0] == 0
    assert candidate.cum_s[-1] == 30_000
    assert candidate.cum_s[500] == pytest.approx(15_000, abs=1)  # mile 250 of 500
    assert all(a <= b for a, b in zip(candidate.cum_s, candidate.cum_s[1:], strict=False))


def test_repeated_vertices_keep_a_non_decreasing_profile(respx_mock: respx.MockRouter) -> None:
    coords = [STRAIGHT[0], STRAIGHT[0], STRAIGHT[1]]
    raw = route(coords, 60)
    raw["progress"] = [
        {"pointIndex": 0, "travelTimeInSeconds": 0},
        {"pointIndex": 1, "travelTimeInSeconds": 10},
        {"pointIndex": 2, "travelTimeInSeconds": 60},
    ]
    answer(respx_mock, raw)

    (candidate,) = calculate()

    assert candidate.cum_s == [0.0, 10.0, 60.0]


def test_via_point_legs_join_into_one_line(respx_mock: respx.MockRouter) -> None:
    answer(respx_mock, route(STRAIGHT, 30_000, legs=2, progress_every=7))

    (candidate,) = calculate([DALLAS, VIA, DENVER], alternatives=0)

    # The via vertex closes one leg and opens the next, so it appears twice.
    assert len(candidate.coords) == len(STRAIGHT) + 1
    assert candidate.cum_s[-1] == 30_000
    assert all(a <= b for a, b in zip(candidate.cum_s, candidate.cum_s[1:], strict=False))


def test_roads_are_the_two_longest_numbers_in_driving_order(
    respx_mock: respx.MockRouter,
) -> None:
    roads = (
        ("US-287 N", 0, 300),  # 150 mi
        ("SH-114 W", 300, 320),  # 10 mi: shortest, left out
        ("I-25 N", 320, 500),  # 90 mi
        ("US-287 N", 500, 600),  # 50 mi more
        ("I-25 N", 600, 1000),  # 200 mi: I-25 N is longest overall
    )
    answer(respx_mock, route(STRAIGHT, 30_000, roads=roads))

    (candidate,) = calculate()

    assert candidate.roads == ("US-287 N", "I-25 N")


def test_routes_without_road_numbers_have_no_roads(respx_mock: respx.MockRouter) -> None:
    raw = route(STRAIGHT, 30_000, roads=(("I-25 N", 0, 100),))
    del raw["sections"][-1]["roadNumbers"]
    raw["sections"].append(
        {"startPointIndex": 0, "endPointIndex": 9, "sectionType": "TRAVEL_MODE"}
    )
    answer(respx_mock, raw)

    (candidate,) = calculate()

    assert candidate.roads == ()


# Like the live Brownsville -> Laredo route C: in the US, then on MEX-2, then back.
THROUGH_MEXICO = route(
    STRAIGHT, 31_000, countries=(("USA", 0, 46), ("MEX", 46, 900), ("USA", 900, 1000))
)
NO_COUNTRIES = {**route(STRAIGHT, 32_000), "sections": []}
OUTSIDE_THE_BOX = route([(lon, lat - 9.0) for lon, lat in STRAIGHT], 33_000)  # into Mexico
_FERRY = route(STRAIGHT, 34_000)
# Shaped like the live Isle Royale -> Duluth answer: a FERRY section beside the US one.
BY_FERRY = {
    **_FERRY,
    "sections": [
        {"startPointIndex": 0, "endPointIndex": 40, "sectionType": "FERRY"},
        *_FERRY["sections"],
    ],
}


@pytest.mark.parametrize(
    "abroad",
    [THROUGH_MEXICO, NO_COUNTRIES, OUTSIDE_THE_BOX, BY_FERRY],
    ids=["through-mexico", "no-countries", "outside-the-box", "by-ferry"],
)
def test_a_route_that_leaves_the_us_is_dropped(
    respx_mock: respx.MockRouter, abroad: dict[str, object]
) -> None:
    answer(respx_mock, route(STRAIGHT, 30_000), abroad)

    assert [r.duration_s for r in calculate()] == [30_000]


def test_when_every_route_leaves_the_us_there_is_no_route(respx_mock: respx.MockRouter) -> None:
    answer(respx_mock, THROUGH_MEXICO, OUTSIDE_THE_BOX, BY_FERRY)

    with pytest.raises(NoRouteFound):
        calculate()


@pytest.mark.parametrize("code", ["NO_ROUTE_FOUND", "MAP_MATCHING_FAILURE"])
def test_no_route_body_is_no_route_found(respx_mock: respx.MockRouter, code: str) -> None:
    no_route = {**NO_ROUTE_BODY, "detailedError": {**NO_ROUTE_BODY["detailedError"], "code": code}}
    call = respx_mock.get(url__regex=URL_PATTERN).respond(400, json=no_route)

    with pytest.raises(NoRouteFound) as info:
        calculate()
    assert info.value.upstream == "routing"
    assert call.call_count == 1  # not retried


def _missing_progress_end() -> dict[str, object]:
    raw = route(STRAIGHT, 30_000)
    raw["progress"] = raw["progress"][:-1]  # last vertex has no time
    return raw


def _progress_backwards() -> dict[str, object]:
    raw = route(STRAIGHT, 30_000)
    raw["progress"][1]["travelTimeInSeconds"] = 10**6
    return raw


def _progress_ends_early() -> dict[str, object]:
    raw = route(STRAIGHT, 30_000)
    raw["summary"]["travelTimeInSeconds"] = 30_002  # progress ends 2 s before the arrival
    return raw


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(400, json={"detailedError": {"code": "INVALID_REQUEST"}}),
        httpx.Response(400, text="<html>"),
        httpx.Response(403, json={"detailedError": {"code": "FORBIDDEN"}}),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"routes": []}),
        httpx.Response(200, json={"formatVersion": "0.0.12"}),
        httpx.Response(200, json=body({"summary": {}})),
        httpx.Response(200, json=body(_missing_progress_end())),
        httpx.Response(200, json=body(_progress_backwards())),
        httpx.Response(200, json=body(_progress_ends_early())),
    ],
)
def test_unexpected_answers_are_bad_responses(
    respx_mock: respx.MockRouter, response: httpx.Response
) -> None:
    respx_mock.get(url__regex=URL_PATTERN).mock(return_value=response)

    with pytest.raises(UpstreamBadResponse) as info:
        calculate()
    assert info.value.upstream == "routing"
    assert KEY not in str(info.value)


def test_server_errors_are_retried_once_then_unavailable(respx_mock: respx.MockRouter) -> None:
    call = respx_mock.get(url__regex=URL_PATTERN).respond(503)

    with pytest.raises(UpstreamUnavailable):
        calculate()
    assert call.call_count == 2


@pytest.mark.parametrize("may_retry", [lambda: False, None], ids=["refused", "never"])
def test_a_call_that_may_not_retry_is_sent_once(
    respx_mock: respx.MockRouter, sleeps: list[float], may_retry: Callable[[], bool] | None
) -> None:
    call = respx_mock.get(url__regex=URL_PATTERN).respond(503)

    with pytest.raises(UpstreamUnavailable):
        tomtom.calculate([DALLAS, DENVER], 2, Deadline(25), may_retry=may_retry)
    assert call.call_count == 1
    # Refused after the backoff, so it was waited out; never retrying waits for nothing.
    assert len(sleeps) == (1 if may_retry else 0)


def test_timeouts_are_typed(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(url__regex=URL_PATTERN).mock(side_effect=httpx.ReadTimeout("slow"))

    with pytest.raises(UpstreamTimeout):
        calculate()


def test_rate_limits_are_typed_with_the_wait(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(url__regex=URL_PATTERN).respond(429, headers={"Retry-After": "30"})

    with pytest.raises(UpstreamRateLimited) as info:
        calculate()
    assert info.value.retry_after_s == 30


def test_a_huge_retry_after_is_capped_at_an_hour(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(url__regex=URL_PATTERN).respond(429, headers={"Retry-After": "99999999"})

    with pytest.raises(UpstreamRateLimited) as info:
        calculate()
    assert info.value.retry_after_s == 3600  # the shared client's cap (http.py)


@pytest.mark.parametrize(
    "server", [HEADERS_FOREVER, BODY_FOREVER], ids=["dripping-headers", "dripping-body"]
)
def test_a_dripping_route_server_is_cut_off_at_the_deadline(
    settings: Settings, server: tuple[bytes, bytes]
) -> None:
    # The routing client is the shared bounded one: a byte at a time cannot outlast the
    # deadline, as it would with httpx's per-read timeouts.
    with drip_server(*server) as url:
        settings.TOMTOM_BASE_URL = url
        start = time.monotonic()
        with pytest.raises(SearchDeadlineExceeded):
            tomtom.calculate([DALLAS, DENVER], 2, Deadline(1.0))
        elapsed = time.monotonic() - start

    assert 1.0 <= elapsed < 1.5


def test_the_key_never_reaches_a_log_line_even_at_debug(
    respx_mock: respx.MockRouter, caplog: pytest.LogCaptureFixture
) -> None:
    respx_mock.get(url__regex=URL_PATTERN).mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json=body(route(STRAIGHT, 1)))]
    )
    caplog.set_level(logging.DEBUG)

    calculate()

    assert KEY not in caplog.text


def test_length_conversion_uses_the_units_constant(respx_mock: respx.MockRouter) -> None:
    answer(respx_mock, route(STRAIGHT, 30_000, length_m=METERS_PER_MILE * 123))

    (candidate,) = calculate()

    assert candidate.length_mi == pytest.approx(123, abs=1e-3)
