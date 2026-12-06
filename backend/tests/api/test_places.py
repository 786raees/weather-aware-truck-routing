import logging
import time

import httpx
import pytest
import respx
from django.test import Client
from pytest_django.fixtures import Settings

from tests.api.error_shape import assert_error
from tests.clients.geoapify_data import AUTOCOMPLETE_URL, KEY, load
from truckwx.api import views
from truckwx.api.throttling import WindowRateThrottle
from truckwx.services import places
from truckwx.services.deadline import PLACES_DEADLINE_S, Deadline

URL = "/api/v1/places"


@pytest.fixture(autouse=True)
def _key(settings: Settings) -> None:
    settings.GEOAPIFY_API_KEY = KEY
    settings.GEOAPIFY_BASE_URL = "https://api.geoapify.com"


def recorded(respx_mock: respx.MockRouter, text: str) -> respx.Route:
    return respx_mock.get(AUTOCOMPLETE_URL).respond(200, json=load(text))


def test_dall_lists_dallas_texas_first_with_its_timezone(
    client: Client, respx_mock: respx.MockRouter
) -> None:
    recorded(respx_mock, "dall")

    response = client.get(URL, {"q": "dall"})

    assert response.status_code == 200
    results = response.json()["results"]
    assert 1 <= len(results) <= 5
    first = results[0]
    assert first["label"] == "Dallas, TX, USA"
    assert first["name"] == "Dallas"
    assert first["region"] == "TX"
    assert first["timezone"] == "America/Chicago"
    assert first["id"].startswith("geoapify:")
    assert type(first["lat"]) is float
    assert type(first["lon"]) is float
    assert set(first) == {"id", "label", "name", "region", "lat", "lon", "timezone"}


@pytest.mark.parametrize(
    ("q", "message"),
    [
        ("da", "Ensure this field has at least 3 characters."),
        ("  da  ", "Ensure this field has at least 3 characters."),  # counted after trimming
        ("d" * 101, "Ensure this field has no more than 100 characters."),
        ("", "This field may not be blank."),
    ],
)
def test_query_length_outside_3_to_100_is_invalid(client: Client, q: str, message: str) -> None:
    error = assert_error(client.get(URL, {"q": q}), 400, "invalid_input")

    assert error["details"] == {"fields": {"q": [message]}}


def test_missing_query_is_invalid(client: Client) -> None:
    error = assert_error(client.get(URL), 400, "invalid_input")

    assert error["details"] == {"fields": {"q": ["This field is required."]}}


@pytest.mark.parametrize("length", [3, 100])
def test_query_length_bounds_are_accepted(
    client: Client, respx_mock: respx.MockRouter, length: int
) -> None:
    recorded(respx_mock, "dall")

    assert client.get(URL, {"q": "d" * length}).status_code == 200


def test_only_places_outside_the_lower_48_gives_an_empty_list(
    client: Client, respx_mock: respx.MockRouter
) -> None:
    recorded(respx_mock, "kaneohe")

    response = client.get(URL, {"q": "kaneohe"})

    assert response.status_code == 200
    assert response.json() == {"results": []}


def test_canadian_places_are_left_out(client: Client, respx_mock: respx.MockRouter) -> None:
    recorded(respx_mock, "toronto")

    labels = [r["label"] for r in client.get(URL, {"q": "toronto"}).json()["results"]]

    assert labels == ["Toronto, IA, USA", "Toronto, KS, USA"]


@pytest.mark.parametrize(
    ("q", "timezone"),
    [
        ("denver", "America/Denver"),
        ("phoenix", "America/Phoenix"),
        ("el paso", "America/Denver"),
        ("chicago", "America/Chicago"),
    ],
)
def test_timezones_of_reference_cities(
    client: Client, respx_mock: respx.MockRouter, q: str, timezone: str
) -> None:
    recorded(respx_mock, q)

    assert client.get(URL, {"q": q}).json()["results"][0]["timezone"] == timezone


def test_same_normalised_query_calls_upstream_once(
    client: Client, respx_mock: respx.MockRouter
) -> None:
    route = recorded(respx_mock, "dall")

    first = client.get(URL, {"q": " Dall "}).json()
    second = client.get(URL, {"q": "dall"}).json()

    assert route.call_count == 1
    assert first == second


UPSTREAM_FAILURES = [
    (httpx.ReadTimeout("slow"), 504, "upstream_timeout"),
    (httpx.Response(500), 502, "upstream_unavailable"),
    (httpx.Response(503), 502, "upstream_unavailable"),
    (httpx.ConnectError("refused"), 502, "upstream_unavailable"),
    (httpx.Response(401, json={"error": "Unauthorized"}), 502, "upstream_unavailable"),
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
    respx_mock.get(AUTOCOMPLETE_URL).mock(side_effect=[upstream, upstream])

    error = assert_error(client.get(URL, {"q": "dall"}), status, code)

    assert error["details"]["upstream"] == "geocoding"


def test_upstream_rate_limit_tells_the_client_when_to_retry(
    client: Client, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(AUTOCOMPLETE_URL).respond(429, headers={"Retry-After": "30"})

    response = client.get(URL, {"q": "dall"})

    error = assert_error(response, 503, "upstream_quota_exhausted")
    assert error["details"] == {"upstream": "geocoding", "retry_after_s": 30}
    assert response["Retry-After"] == "30"


def test_request_301_from_one_ip_is_rate_limited(
    client: Client, respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [1_000_000.0]
    monkeypatch.setattr(WindowRateThrottle, "timer", lambda self: clock[0])
    recorded(respx_mock, "dall")
    for _ in range(300):
        assert (
            client.get(URL, {"q": "dall"}, HTTP_X_FORWARDED_FOR="203.0.113.7").status_code == 200
        )
    clock[0] += 60

    response = client.get(URL, {"q": "dall"}, HTTP_X_FORWARDED_FOR="203.0.113.7")

    error = assert_error(response, 429, "rate_limited")
    assert error["details"] == {"retry_after_s": 540}
    assert response["Retry-After"] == "540"
    other = client.get(URL, {"q": "dall"}, HTTP_X_FORWARDED_FOR="198.51.100.4")
    assert other.status_code == 200
    spoofed = client.get(URL, {"q": "dall"}, HTTP_X_FORWARDED_FOR="198.51.100.4, 203.0.113.7")
    assert spoofed.status_code == 429


def test_a_bug_in_the_view_is_a_500_without_a_stack_trace(
    client: Client, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*args: object) -> None:
        raise ZeroDivisionError("division by zero in places")

    monkeypatch.setattr(places, "search", broken)

    with caplog.at_level(logging.ERROR):
        response = client.get(URL, {"q": "dall"})

    error = assert_error(response, 500, "internal_error")
    assert b"Traceback" not in response.content
    assert b"ZeroDivisionError" not in response.content
    assert any(error["details"]["request_id"] in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize(
    "upstream",
    [
        httpx.Response(200, json=load("dall")),
        httpx.Response(500),
        httpx.Response(401, json={"error": "Unauthorized"}),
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
    respx_mock.get(AUTOCOMPLETE_URL).mock(side_effect=[upstream, upstream])
    caplog.set_level(logging.DEBUG)

    response = client.get(URL, {"q": "dall"})

    assert KEY.encode() not in response.content
    assert all(KEY not in value for value in response.headers.values())
    assert KEY not in caplog.text


@pytest.mark.perf
def test_a_cached_query_answers_in_under_20_ms(
    client: Client, respx_mock: respx.MockRouter
) -> None:
    recorded(respx_mock, "dall")
    client.get(URL, {"q": "dall"})

    start = time.perf_counter()
    response = client.get(URL, {"q": "dall"})

    assert response.status_code == 200
    assert (time.perf_counter() - start) * 1000 < 20


def test_a_hung_geocoder_answers_504_within_the_places_budget(
    client: Client,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    now = [0.0]

    def hung(request: httpx.Request) -> httpx.Response:
        now[0] += request.extensions["timeout"]["read"]
        raise httpx.ReadTimeout("hung")

    respx_mock.get(AUTOCOMPLETE_URL).mock(side_effect=hung)
    monkeypatch.setattr(views, "Deadline", lambda s: Deadline(s, clock=lambda: now[0]))

    with caplog.at_level(logging.WARNING, logger="truckwx.api.errors"):
        response = client.get(URL, {"q": "dall"})

    error = assert_error(response, 504, "upstream_timeout")
    assert error["details"] == {"upstream": "geocoding"}
    assert error["message"] == "Place search is unavailable. Try again."
    assert now[0] <= PLACES_DEADLINE_S
    assert "upstream geocoding failed" in caplog.text


def test_head_answers_like_get_without_a_body(
    client: Client, respx_mock: respx.MockRouter
) -> None:
    recorded(respx_mock, "dall")

    response = client.head(URL, {"q": "dall"})

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"
    assert response.content == b""


def test_head_with_a_bad_query_is_still_a_400(client: Client) -> None:
    response = client.head(URL, {"q": "da"})

    assert response.status_code == 400
    assert response.content == b""


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_writes_are_not_allowed(client: Client, method: str) -> None:
    response = getattr(client, method)(URL)

    assert_error(response, 405, "method_not_allowed")
    assert set(response["Allow"].split(", ")) == {"GET", "HEAD", "OPTIONS"}
