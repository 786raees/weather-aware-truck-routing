"""One httpx client factory and one request path: explicit timeouts, at most one retry.

Retries only a timeout, a 5xx, or a 429 whose `Retry-After` is at most 2 s, and only when the
deadline leaves room for the wait (rule.md §8, ARCHITECTURE §2.3).
"""

import math
import random
import time
from typing import Any, Final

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


def _timeout(remaining_s: float) -> httpx.Timeout:
    return httpx.Timeout(
        connect=min(CONNECT_TIMEOUT_S, remaining_s),
        read=min(READ_TIMEOUT_S, remaining_s),
        write=min(WRITE_TIMEOUT_S, remaining_s),
        pool=min(POOL_TIMEOUT_S, remaining_s),
    )


def make_client() -> httpx.Client:
    """A keep-alive client to share per upstream; its default timeouts are the rule.md caps."""
    return httpx.Client(timeout=_timeout(READ_TIMEOUT_S))


def _retry_after_s(response: httpx.Response) -> int | None:
    # Only the delta-seconds form; an HTTP date is treated as "unknown" and not retried.
    try:
        return max(0, math.ceil(float(response.headers.get("Retry-After", ""))))
    except (ValueError, OverflowError):  # missing, "nan", "inf"
        return None


def _send(
    client: httpx.Client,
    method: str,
    url: str,
    budget_s: float,
    deadline: Deadline,
    **kwargs: Any,  # noqa: ANN401 - passed through to httpx unchanged
) -> httpx.Response:
    """One attempt whose whole duration, not only each read, stays within `budget_s`.

    httpx's read timeout restarts with every chunk, so an upstream that drips a byte every
    few seconds would never time out; the body is streamed and the clock checked per chunk.
    """
    left_at_start = deadline.remaining()
    with client.stream(method, url, timeout=_timeout(budget_s), **kwargs) as response:
        body = bytearray()
        for chunk in response.iter_raw():
            body += chunk
            if left_at_start - deadline.remaining() >= budget_s:
                raise httpx.ReadTimeout("response outlasted its budget", request=response.request)
    # Raw (still encoded) bytes and the original headers, so httpx decodes the body as usual.
    return httpx.Response(
        response.status_code,
        headers=response.headers,
        content=bytes(body),
        request=response.request,
    )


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

    `attempt_timeout_s` caps each phase of each attempt further, so a caller with a short
    budget still gets its one retry. Raises the typed errors from `clients/errors.py`, or
    `SearchDeadlineExceeded` when the deadline is spent before or during the call.
    """
    error: UpstreamError
    for attempt in range(2):
        remaining = min(deadline.check(), attempt_timeout_s)
        try:
            response = _send(client, method, url, remaining, deadline, **kwargs)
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
        if attempt == 1 or wait >= deadline.remaining():
            break
        _sleep(wait)
    deadline.check()  # a call cut short by the deadline is a spent search, not a failed upstream
    raise error
