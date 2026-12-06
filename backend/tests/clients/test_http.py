import gzip
import json
import logging
import socket
import threading
import time
from collections.abc import Callable
from typing import Any

import httpcore
import httpx
import pytest
import respx

from tests.drip_server import BODY_FOREVER, HEADERS_FOREVER, drip_server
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


@pytest.mark.parametrize(
    ("header", "wait"), [("30", 30), ("3600", 3600), ("99999999999999999999", 3600)]
)
def test_429_with_long_retry_after_is_not_retried(
    respx_mock: respx.MockRouter, header: str, wait: int
) -> None:
    route = respx_mock.get(URL).respond(429, headers={"Retry-After": header})
    with pytest.raises(UpstreamRateLimited) as raised:
        send()
    assert raised.value.retry_after_s == wait  # at most an hour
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


def test_a_compressed_body_is_decoded(respx_mock: respx.MockRouter) -> None:
    body = gzip.compress(json.dumps({"ok": True}).encode())
    respx_mock.get(URL).respond(200, content=body, headers={"Content-Encoding": "gzip"})

    assert send().json() == {"ok": True}


MARGIN_S = 0.5  # scheduling slack on a busy machine; a drip without the limit runs forever


def timed(url: str, deadline: Deadline, **kwargs: Any) -> tuple[type[Exception], float]:  # noqa: ANN401
    """Call a real server; return the exception type raised and the wall-clock seconds."""
    start = time.monotonic()
    with pytest.raises(Exception) as info:
        http.request(
            http.make_client(), "GET", url, upstream="weather", deadline=deadline, **kwargs
        )
    return info.type, time.monotonic() - start


@pytest.mark.parametrize(
    "server", [HEADERS_FOREVER, BODY_FOREVER], ids=["dripping-headers", "dripping-body"]
)
def test_a_dripping_server_is_cut_off_at_the_deadline(server: tuple[bytes, bytes]) -> None:
    threads_before = threading.active_count()
    with drip_server(*server) as url:
        raised, elapsed = timed(url, Deadline(1.0))

    assert raised is SearchDeadlineExceeded  # the request's own budget ran out
    assert 1.0 <= elapsed < 1.0 + MARGIN_S
    assert threading.active_count() == threads_before  # the client started no threads


@pytest.mark.parametrize(
    "server", [HEADERS_FOREVER, BODY_FOREVER], ids=["dripping-headers", "dripping-body"]
)
def test_each_attempt_is_cut_off_at_its_own_cap(
    server: tuple[bytes, bytes], sleeps: list[float]
) -> None:
    with drip_server(*server) as url:
        raised, elapsed = timed(url, Deadline(5.0), attempt_timeout_s=0.4)

    assert raised is UpstreamTimeout  # two capped attempts, deadline not spent
    assert len(sleeps) == 1  # one retry
    assert 0.8 <= elapsed < 0.8 + MARGIN_S


REAL_GETADDRINFO = socket.getaddrinfo
UNREACHABLE = ["10.255.255.1", "10.255.255.2", "10.255.255.3"]  # private, nothing answers


def resolving(monkeypatch: pytest.MonkeyPatch, name: str, lookup: Callable[[], list[str]]) -> None:
    """Make `name` resolve to what `lookup` returns; other names resolve as usual."""

    def getaddrinfo(host: str, port: int, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        if host != name:
            return REAL_GETADDRINFO(host, port, *args, **kwargs)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in lookup()]

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


def test_several_unreachable_addresses_share_one_attempt_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resolving(monkeypatch, "multi.test", lambda: UNREACHABLE)

    raised, elapsed = timed("http://multi.test/x", Deadline(10.0), attempt_timeout_s=1.0)

    # A timeout where packets to 10.x are dropped, refused at once where there is no route.
    assert raised in (UpstreamTimeout, UpstreamUnavailable)
    assert elapsed < 2 * 1.0 + MARGIN_S  # two attempts of 1 s, not 1 s per address


def test_a_stalled_name_lookup_is_cut_off_at_the_attempt_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answer = threading.Event()

    def stalled() -> list[str]:
        answer.wait(30)  # a resolver that does not answer
        return ["127.0.0.1"]

    resolving(monkeypatch, "slowdns.test", stalled)
    try:
        raised, elapsed = timed("http://slowdns.test/x", Deadline(10.0), attempt_timeout_s=1.0)
    finally:
        answer.set()  # frees the lookup workers

    assert raised is UpstreamTimeout
    assert 2 * 1.0 <= elapsed < 2 * 1.0 + MARGIN_S


def test_the_next_address_is_tried_when_one_refuses(monkeypatch: pytest.MonkeyPatch) -> None:
    answer = (b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok", b" ")
    with drip_server(*answer) as url:  # listens on 127.0.0.1 only: 127.0.0.2 refuses
        resolving(monkeypatch, "two.test", lambda: ["127.0.0.2", "127.0.0.1"])
        response = http.request(
            http.make_client(),
            "GET",
            url.replace("127.0.0.1", "two.test"),
            upstream="weather",
            deadline=Deadline(10.0),
        )

    assert response.text == "ok"


def test_lookups_given_up_on_leave_the_pool_free(monkeypatch: pytest.MonkeyPatch) -> None:
    resolver_free = threading.Event()
    stalled_calls: list[str] = []

    def getaddrinfo(host: str, port: int, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        if host == "stall.test":
            stalled_calls.append(host)
            resolver_free.wait(30)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    try:
        for _ in range(http.LOOKUP_WORKERS + 2):  # 4 hold the workers, 2 wait in the queue
            with pytest.raises(httpcore.ConnectTimeout):
                http._addresses("stall.test", 80, 0.05)
    finally:
        resolver_free.set()

    start = time.monotonic()
    assert http._addresses("healthy.test", 80, 5.0) == ["127.0.0.1"]
    assert time.monotonic() - start < MARGIN_S
    # The 2 queued lookups were cancelled: the resolver never saw them.
    assert len(stalled_calls) == http.LOOKUP_WORKERS
