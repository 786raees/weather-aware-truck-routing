import pytest
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory

from tests.api.error_shape import assert_error
from truckwx.api.throttling import (
    PlacesThrottle,
    RoutesThrottle,
    ScoringThrottle,
    WindowRateThrottle,
)

TEN_MIN_S = 600


@api_view(["GET"])
@throttle_classes([PlacesThrottle])
def limited(request: Request) -> Response:
    return Response({"ok": True})


def get(forwarded_for: str | None = None) -> Response:
    headers = {} if forwarded_for is None else {"HTTP_X_FORWARDED_FOR": forwarded_for}
    response: Response = limited(APIRequestFactory().get("/x", **headers))
    return response.render()


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The throttle clock; tests move it by changing `now[0]`."""
    clock = [1_000_000.0]
    monkeypatch.setattr(WindowRateThrottle, "timer", lambda self: clock[0])
    return clock


@pytest.mark.parametrize(
    ("rate", "parsed"),
    [("300/10m", (300, 600)), ("30/10m", (30, 600)), ("5/s", (5, 1)), ("7/2h", (7, 7200))],
)
def test_parse_rate_takes_a_unit_count(rate: str, parsed: tuple[int, int]) -> None:
    assert WindowRateThrottle.parse_rate(PlacesThrottle(), rate) == parsed


def test_parse_rate_without_a_rate_disables_the_limit() -> None:
    assert WindowRateThrottle.parse_rate(PlacesThrottle(), None) == (None, None)


@pytest.mark.parametrize(
    ("throttle", "limit"), [(PlacesThrottle, 300), (RoutesThrottle, 30), (ScoringThrottle, 240)]
)
def test_scopes_have_the_nfr_r4_limits_per_ten_minutes(
    throttle: type[WindowRateThrottle], limit: int
) -> None:
    instance = throttle()
    assert (instance.num_requests, instance.duration) == (limit, TEN_MIN_S)


def test_request_301_in_ten_minutes_is_rate_limited(now: list[float]) -> None:
    for _ in range(300):
        assert get("203.0.113.7").status_code == 200
    now[0] += 120

    response = get("203.0.113.7")

    error = assert_error(response, 429, "rate_limited")
    assert error["details"] == {"retry_after_s": TEN_MIN_S - 120}
    assert response["Retry-After"] == str(TEN_MIN_S - 120)
    assert get("198.51.100.4").status_code == 200  # another client is unaffected


def test_a_spoofed_forwarded_for_prefix_is_ignored(now: list[float]) -> None:
    # The proxy appends the real address last; whatever the client sent before it is noise.
    for i in range(300):
        assert get(f"10.0.0.{i % 250}, 203.0.113.7").status_code == 200

    assert_error(get("192.0.2.99, 203.0.113.7"), 429, "rate_limited")


def test_the_window_slides(now: list[float]) -> None:
    for _ in range(300):
        get("203.0.113.7")
    assert get("203.0.113.7").status_code == 429

    now[0] += TEN_MIN_S + 1

    assert get("203.0.113.7").status_code == 200


def test_without_forwarded_for_the_socket_address_is_the_client(now: list[float]) -> None:
    for _ in range(300):
        get()

    assert get().status_code == 429
    assert get("203.0.113.7").status_code == 200
