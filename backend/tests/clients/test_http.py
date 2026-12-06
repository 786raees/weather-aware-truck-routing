import gzip
import json
import logging
from collections.abc import Iterator

import httpx
import pytest
import respx

from truckwx.clients import http
from truckwx.clients.errors import UpstreamRateLimited, UpstreamTimeout, UpstreamUnavailable
from truckwx.services.deadline import Deadline, SearchDeadlineExceeded

URL = "https://upstream.test/v1/thing"


def long_deadline() -> Deadline:
    return Deadline(25, clock=lambda: 0.0)


def send(deadline: Deadline | None = None) -> httpx.Response:
    return http.request(
        http.make_client(), "GET", URL, upstream="weather", deadline=deadline or long_deadline()
    )


def test_client_has_explicit_timeouts() -> None:
    assert http.make_client().timeout == httpx.Timeout(connect=5, read=15, write=5, pool=2)


def test_every_request_carries_explicit_timeouts(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(URL).respond(200)
    send()
    assert route.calls.last.request.extensions["timeout"] == {
        "connect": 5.0,
        "read": 15.0,
        "write": 5.0,
        "pool": 2.0,
    }


def test_timeouts_are_capped_to_the_deadline(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(URL).respond(200)
    send(Deadline(1, clock=lambda: 0.0))
    timeout = route.calls.last.request.extensions["timeout"]
    assert timeout["read"] <= 1
    assert max(timeout.values()) <= 1


def test_attempt_timeout_caps_each_phase_of_each_attempt(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(URL).mock(side_effect=httpx.ReadTimeout("hung"))
    with pytest.raises(UpstreamTimeout):
        http.request(
            http.make_client(),
            "GET",
            URL,
            upstream="geocoding",
            deadline=long_deadline(),
            attempt_timeout_s=4,
        )
    assert route.call_count == 2
    for call in route.calls:
        assert call.request.extensions["timeout"] == {
            "connect": 4.0,
            "read": 4.0,
            "write": 4.0,
            "pool": 2.0,
        }


def test_spent_deadline_raises_without_calling(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(URL).respond(200)
    with pytest.raises(SearchDeadlineExceeded):
        send(Deadline(0))
    assert route.call_count == 0


def test_deadline_that_ends_during_the_call_is_a_spent_search(
    respx_mock: respx.MockRouter,
) -> None:
    now = [0.0]

    def slow(request: httpx.Request) -> httpx.Response:
        now[0] = 1.0  # the call used the whole 1 s that was left
        raise httpx.ReadTimeout("slow")

    route = respx_mock.get(URL).mock(side_effect=slow)
    with pytest.raises(SearchDeadlineExceeded):
        send(Deadline(1, clock=lambda: now[0]))
    assert route.call_count == 1


def test_timeout_then_success_retries_once(
    respx_mock: respx.MockRouter, sleeps: list[float]
) -> None:
    route = respx_mock.get(URL).mock(
        side_effect=[httpx.ReadTimeout("slow"), httpx.Response(200, json={"ok": True})]
    )
    assert send().json() == {"ok": True}
    assert route.call_count == 2
    assert len(sleeps) == 1
    assert 0.2 <= sleeps[0] <= 0.6  # 0.4 s with jitter


def test_two_timeouts_raise_upstream_timeout(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(URL).mock(side_effect=httpx.ConnectTimeout("slow"))
    with pytest.raises(UpstreamTimeout) as raised:
        send()
    assert raised.value.upstream == "weather"
    assert route.call_count == 2


def test_two_5xx_raise_upstream_unavailable(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(URL).respond(500)
    with pytest.raises(UpstreamUnavailable):
        send()
    assert route.call_count == 2


def test_5xx_then_success_returns_the_success(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(URL).mock(side_effect=[httpx.Response(503), httpx.Response(200)])
    assert send().status_code == 200


def test_429_with_long_retry_after_is_not_retried(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(URL).respond(429, headers={"Retry-After": "30"})
    with pytest.raises(UpstreamRateLimited) as raised:
        send()
    assert raised.value.retry_after_s == 30
    assert route.call_count == 1


def test_429_with_short_retry_after_waits_and_retries(
    respx_mock: respx.MockRouter, sleeps: list[float]
) -> None:
    respx_mock.get(URL).mock(
        side_effect=[httpx.Response(429, headers={"Retry-After": "2"}), httpx.Response(200)]
    )
    assert send().status_code == 200
    assert sleeps == [2]


def test_429_twice_raises_rate_limited(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(URL).respond(429, headers={"Retry-After": "1"})
    with pytest.raises(UpstreamRateLimited) as raised:
        send()
    assert raised.value.retry_after_s == 1
    assert route.call_count == 2


@pytest.mark.parametrize("header", [None, "Wed, 21 Oct 2026 07:28:00 GMT", "inf", "nan"])
def test_429_without_usable_retry_after_is_not_retried(
    respx_mock: respx.MockRouter, header: str | None
) -> None:
    headers = {"Retry-After": header} if header else {}
    route = respx_mock.get(URL).respond(429, headers=headers)
    with pytest.raises(UpstreamRateLimited) as raised:
        send()
    assert raised.value.retry_after_s is None
    assert route.call_count == 1


def test_no_retry_when_the_wait_would_outlast_the_deadline(
    respx_mock: respx.MockRouter, sleeps: list[float]
) -> None:
    route = respx_mock.get(URL).respond(429, headers={"Retry-After": "2"})
    with pytest.raises(UpstreamRateLimited):
        send(Deadline(1.5, clock=lambda: 0.0))
    assert route.call_count == 1
    assert sleeps == []


def test_connection_error_is_unavailable_without_retry(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(URL).mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(UpstreamUnavailable):
        send()
    assert route.call_count == 1


def test_4xx_is_returned_for_the_client_to_read(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(URL).respond(400, json={"reason": "bad"})
    assert send().status_code == 400
    assert route.call_count == 1


def test_request_urls_stay_out_of_info_logs(
    respx_mock: respx.MockRouter, caplog: pytest.LogCaptureFixture
) -> None:
    respx_mock.get(URL).respond(200)
    with caplog.at_level(logging.DEBUG):
        send()
    assert "upstream.test" not in caplog.text


class Drip(httpx.SyncByteStream):
    """A body that sends one byte every 3 s on a fake clock, for up to 10 minutes."""

    def __init__(self, now: list[float]) -> None:
        self.now = now

    def __iter__(self) -> Iterator[bytes]:
        for _ in range(200):
            self.now[0] += 3.0  # under any read timeout, so httpx alone would never stop it
            yield b" "


def test_a_dripping_body_times_out_within_the_attempt_cap(respx_mock: respx.MockRouter) -> None:
    now = [0.0]
    route = respx_mock.get(URL).mock(side_effect=lambda r: httpx.Response(200, stream=Drip(now)))

    with pytest.raises(UpstreamTimeout):
        http.request(
            http.make_client(),
            "GET",
            URL,
            upstream="geocoding",
            deadline=Deadline(25, clock=lambda: now[0]),
            attempt_timeout_s=4,
        )
    assert route.call_count == 2
    assert now[0] <= 2 * (4 + 3)  # each attempt stopped within one chunk of its 4 s


def test_a_dripping_body_cannot_outlast_the_search_deadline(
    respx_mock: respx.MockRouter,
) -> None:
    now = [0.0]
    respx_mock.get(URL).mock(side_effect=lambda r: httpx.Response(200, stream=Drip(now)))

    with pytest.raises(SearchDeadlineExceeded):
        send(Deadline(25, clock=lambda: now[0]))
    assert now[0] <= 25 + 3


def test_a_compressed_body_is_decoded(respx_mock: respx.MockRouter) -> None:
    body = gzip.compress(json.dumps({"ok": True}).encode())
    respx_mock.get(URL).respond(200, content=body, headers={"Content-Encoding": "gzip"})

    assert send().json() == {"ok": True}
