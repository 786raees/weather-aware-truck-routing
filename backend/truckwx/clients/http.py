"""One httpx client factory and one request path: explicit timeouts, at most one retry.

Retries only a timeout, a 5xx, or a 429 whose `Retry-After` is at most 2 s, and only when the
deadline leaves room for the wait (rule.md §8, ARCHITECTURE §2.3).

httpx's timeouts are per network operation, so an upstream that drips a byte at a time (in
the headers or the body) would restart the read timeout forever, and a connect gets the
whole timeout once per address and none for the name lookup. Every lookup, connect, TLS
handshake, read and write therefore goes through `_BoundedBackend`, which caps it to what is
left of the attempt on the wall clock: a whole attempt, from the name lookup to the last
byte, ends within its budget (NFR-P6). A lookup the attempt gave up on keeps its worker
thread until the resolver answers; at most `LOOKUP_WORKERS` such threads exist.
"""

import ipaddress
import math
import random
import socket
import ssl
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from typing import Any, Final

import httpcore
import httpx

from truckwx.clients.errors import (
    UpstreamError,
    UpstreamRateLimited,
    UpstreamTimeout,
    UpstreamUnavailable,
)
from truckwx.services.deadline import Deadline

CONNECT_TIMEOUT_S: Final = 5.0
READ_TIMEOUT_S: Final = 15.0
WRITE_TIMEOUT_S: Final = 5.0
POOL_TIMEOUT_S: Final = 2.0
BACKOFF_S: Final = 0.4
MAX_RETRY_AFTER_S: Final = 2
# Longest upstream `Retry-After` passed on: an hour; anything longer is a broken header.
RETRY_AFTER_CAP_S: Final = 3600
LOOKUP_WORKERS: Final = 4

_sleep = time.sleep  # tests replace this so retries do not wait
# Monotonic time by which the current attempt must end; per thread, as sync I/O runs there.
_attempt_end: ContextVar[float] = ContextVar("attempt_end", default=math.inf)
# getaddrinfo has no timeout of its own, so it runs here and the caller waits only its budget.
_lookups = ThreadPoolExecutor(max_workers=LOOKUP_WORKERS, thread_name_prefix="dns-lookup")


def _left(timeout: float | None, expired: type[Exception]) -> float:
    """`timeout` capped to the rest of the attempt; `expired` once nothing is left."""
    left = _attempt_end.get() - time.monotonic()
    if left <= 0:
        raise expired("the attempt outlasted its time budget")
    return left if timeout is None else min(timeout, left)


class _BoundedStream(httpcore.NetworkStream):
    def __init__(self, stream: httpcore.NetworkStream) -> None:
        self._stream = stream

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        return self._stream.read(max_bytes, _left(timeout, httpcore.ReadTimeout))

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self._stream.write(buffer, _left(timeout, httpcore.WriteTimeout))

    def close(self) -> None:
        self._stream.close()

    def start_tls(
        self,
        ssl_context: ssl.SSLContext,
        server_hostname: str | None = None,
        timeout: float | None = None,
    ) -> httpcore.NetworkStream:
        timeout = _left(timeout, httpcore.ConnectTimeout)
        return _BoundedStream(self._stream.start_tls(ssl_context, server_hostname, timeout))

    def get_extra_info(self, info: str) -> Any:  # noqa: ANN401 - httpcore's own signature
        return self._stream.get_extra_info(info)


def _addresses(host: str, port: int, timeout: float) -> list[str]:
    """The IP addresses of `host`, looked up within `timeout`."""
    try:
        return [str(ipaddress.ip_address(host))]  # already an address: nothing to look up
    except ValueError:
        pass
    lookup = _lookups.submit(socket.getaddrinfo, host, port, type=socket.SOCK_STREAM)
    try:
        found = lookup.result(timeout)
    except TimeoutError:  # before OSError, which it subclasses
        lookup.cancel()  # if still queued it never runs, so it holds no worker another needs
        raise httpcore.ConnectTimeout(f"looking up {host} outlasted the attempt") from None
    except OSError as exc:
        raise httpcore.ConnectError(f"looking up {host} failed: {exc}") from exc
    return list(dict.fromkeys(str(info[4][0]) for info in found))


class _BoundedBackend(httpcore.NetworkBackend):
    def __init__(self) -> None:
        self._backend = httpcore.SyncBackend()

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.NetworkStream:
        error: Exception = httpcore.ConnectError(f"{host} has no address")
        for address in _addresses(host, port, _left(timeout, httpcore.ConnectTimeout)):
            try:  # each address gets what is left, not a fresh timeout
                stream = self._backend.connect_tcp(
                    address,
                    port,
                    _left(timeout, httpcore.ConnectTimeout),
                    local_address,
                    socket_options,
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                error = exc
            else:
                return _BoundedStream(stream)
        raise error

    def sleep(self, seconds: float) -> None:
        self._backend.sleep(seconds)


def _timeout(remaining_s: float) -> httpx.Timeout:
    return httpx.Timeout(
        connect=min(CONNECT_TIMEOUT_S, remaining_s),
        read=min(READ_TIMEOUT_S, remaining_s),
        write=min(WRITE_TIMEOUT_S, remaining_s),
        pool=min(POOL_TIMEOUT_S, remaining_s),
    )


def make_client() -> httpx.Client:
    """A keep-alive client to share per upstream; its default timeouts are the rule.md caps."""
    transport = httpx.HTTPTransport()
    # shortcut: httpx has no public option for httpcore's network backend, so it is set on
    # the pool; recheck on an httpx upgrade (test_http checks a dripping server is cut off).
    transport._pool._network_backend = _BoundedBackend()
    return httpx.Client(timeout=_timeout(READ_TIMEOUT_S), transport=transport)


def _retry_after_s(response: httpx.Response) -> int | None:
    # Only the delta-seconds form; an HTTP date is treated as "unknown" and not retried.
    try:
        wait = math.ceil(float(response.headers.get("Retry-After", "")))
    except (ValueError, OverflowError):  # missing, "nan", "inf"
        return None
    return min(RETRY_AFTER_CAP_S, max(0, wait))


def request(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    upstream: str,
    deadline: Deadline,
    attempt_timeout_s: float = math.inf,
    may_retry: Callable[[], bool] | None = lambda: True,
    **kwargs: Any,  # noqa: ANN401 - passed through to httpx unchanged
) -> httpx.Response:
    """Send with timeouts capped to the deadline; return any response below 500 except 429.

    `attempt_timeout_s` caps each attempt as a whole (name lookup to last byte), so a caller
    with a short budget still gets its one retry. `may_retry` is asked after the backoff,
    right before the retry would go out, so a caller with a request cap can take a slot
    or refuse it as things stand then; None means never retry (and never wait for one).
    Raises the typed errors from `clients/errors.py`, or `SearchDeadlineExceeded` when the
    deadline is spent before or during the call.
    """
    error: UpstreamError
    for attempt in range(2):
        remaining = min(deadline.check(), attempt_timeout_s)
        end = _attempt_end.set(time.monotonic() + remaining)
        try:
            response = client.request(method, url, timeout=_timeout(remaining), **kwargs)
        except httpx.TimeoutException:
            error, wait = UpstreamTimeout(upstream), BACKOFF_S * random.uniform(0.5, 1.5)
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable(upstream, f"{upstream} connection failed: {exc}") from exc
        else:
            if response.status_code == httpx.codes.TOO_MANY_REQUESTS:
                retry_after = _retry_after_s(response)
                error = UpstreamRateLimited(upstream, retry_after)
                if retry_after is None or retry_after > MAX_RETRY_AFTER_S:
                    raise error
                wait = retry_after
            elif response.status_code >= httpx.codes.INTERNAL_SERVER_ERROR:
                error = UpstreamUnavailable(
                    upstream, f"{upstream} answered {response.status_code}"
                )
                wait = BACKOFF_S * random.uniform(0.5, 1.5)
            else:
                return response
        finally:
            _attempt_end.reset(end)
        if attempt == 1 or may_retry is None or wait >= deadline.remaining():
            break
        _sleep(wait)
        if not may_retry():
            break
    deadline.check()  # a call cut short by the deadline is a spent search, not a failed upstream
    raise error
