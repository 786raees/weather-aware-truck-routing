"""One httpx client factory and one request path: explicit timeouts, at most one retry.

Retries only a timeout, a 5xx, or a 429 whose `Retry-After` is at most 2 s, and only when the
deadline leaves room for the wait (rule.md §8, ARCHITECTURE §2.3).

httpx's timeouts are per network operation, so an upstream that drips a byte at a time (in
the headers or the body) would restart the read timeout forever. Every connect, TLS
handshake, read and write therefore goes through `_BoundedBackend`, which caps it to what is
left of the attempt on the wall clock: a whole attempt ends within its budget (NFR-P6).
"""

import math
import random
import ssl
import time
from collections.abc import Iterable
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

_sleep = time.sleep  # tests replace this so retries do not wait
# Monotonic time by which the current attempt must end; per thread, as sync I/O runs there.
_attempt_end: ContextVar[float] = ContextVar("attempt_end", default=math.inf)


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
        timeout = _left(timeout, httpcore.ConnectTimeout)
        stream = self._backend.connect_tcp(host, port, timeout, local_address, socket_options)
        return _BoundedStream(stream)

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
        return max(0, math.ceil(float(response.headers.get("Retry-After", ""))))
    except (ValueError, OverflowError):  # missing, "nan", "inf"
        return None


def request(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    upstream: str,
    deadline: Deadline,
    attempt_timeout_s: float = math.inf,
    **kwargs: Any,  # noqa: ANN401 - passed through to httpx unchanged
) -> httpx.Response:
    """Send with timeouts capped to the deadline; return any response below 500 except 429.

    `attempt_timeout_s` caps each attempt as a whole (connect to last byte), so a caller
    with a short budget still gets its one retry. Raises the typed errors from
    `clients/errors.py`, or `SearchDeadlineExceeded` when the deadline is spent before or
    during the call.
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
        if attempt == 1 or wait >= deadline.remaining():
            break
        _sleep(wait)
    deadline.check()  # a call cut short by the deadline is a spent search, not a failed upstream
    raise error
