"""Hourly forecasts for many points: dedupe, cache, batch, limit concurrency, guard the quota.

A chunk that fails (timeout, 5xx, bad response, quota) marks only its own points as
`Failure`; the caller turns those into UNKNOWN checkpoints (FR-11, NFR-R3).
"""

import threading
from collections.abc import Collection, Iterable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from enum import Enum
from typing import Final, Literal

from django.core.cache import cache

from truckwx.clients import open_meteo
from truckwx.clients.errors import UpstreamError, UpstreamRateLimited
from truckwx.domain.forecast import HourlySeries
from truckwx.domain.units import SECONDS_PER_MINUTE
from truckwx.services import quota
from truckwx.services.deadline import Deadline, SearchDeadlineExceeded

CACHE_TTL_S: Final = 30 * SECONDS_PER_MINUTE  # NFR-R2
MAX_IN_FLIGHT: Final = 3  # Open-Meteo answers 429 above 5 concurrent requests per client

# Process-wide, so /assessments and /heatmap running at once still share the 3 slots.
_pool = ThreadPoolExecutor(max_workers=MAX_IN_FLIGHT, thread_name_prefix="open-meteo")
_slots = threading.BoundedSemaphore(MAX_IN_FLIGHT)


class Priority(Enum):
    """Who is asking; the value is the share of each quota window that caller may fill."""

    CHECKPOINT = quota.CHECKPOINT_THRESHOLD
    HEATMAP = quota.HEATMAP_THRESHOLD


@dataclass(frozen=True, slots=True)
class Failure:
    reason: Literal["forecast_unavailable", "quota"]


Result = HourlySeries | Failure

# cache_key -> (the chunk fetching it, its place in the chunk), under quota.lock. One process
# serves every request (ADR-09), so a point already being fetched is waited for, not fetched
# again, and planning counts it as free.
_inflight: dict[str, tuple[Future[list[Result]], int]] = {}


def _round(degrees: float) -> float:
    return round(degrees, 2) + 0.0  # + 0.0 turns -0.0 into 0.0, so it cannot make a second key


def cache_key(lat: float, lon: float) -> str:
    """Points within about 1 km share a key (0.01°, finer than every model's grid)."""
    return f"wx:v1:{_round(lat):.2f},{_round(lon):.2f}"


def unfetched(points: Iterable[tuple[float, float]]) -> set[str]:
    """`cache_key`s of `points` that would cost a call: neither cached nor being fetched."""
    keys = {cache_key(lat, lon) for lat, lon in points}
    cached = cache.get_many(list(keys))
    with quota.lock:
        return {key for key in keys if key not in cached and key not in _inflight}


def _land(chunk: list[str], future: Future[list[Result]]) -> None:
    """Cache a finished chunk's series, then stop sharing it: cached first, so a point is
    never both uncached and not in flight. Runs twice per chunk; the second time it changes
    nothing."""
    if not future.cancelled() and future.exception() is None:
        fetched = zip(chunk, future.result(), strict=True)
        cache.set_many(
            {key: value for key, value in fetched if isinstance(value, HourlySeries)},
            timeout=CACHE_TTL_S,
        )
    with quota.lock:
        for key in chunk:
            if key in _inflight and _inflight[key][0] is future:
                del _inflight[key]


def _shared(future: Future[list[Result]], index: int, deadline: Deadline) -> Result:
    try:
        return future.result(timeout=deadline.check())[index]
    except TimeoutError:
        raise SearchDeadlineExceeded from None
    except SearchDeadlineExceeded:  # the request that sent the chunk ran out of time
        return Failure("forecast_unavailable")


def _fetch_chunk(points: list[tuple[float, float]], deadline: Deadline) -> list[Result]:
    with _slots:
        try:
            return list(open_meteo.fetch_hourly(points, deadline))
        except UpstreamRateLimited:
            return [Failure("quota")] * len(points)
        except UpstreamError:
            return [Failure("forecast_unavailable")] * len(points)


def get_series(
    points: Iterable[tuple[float, float]],
    deadline: Deadline,
    priority: Priority = Priority.CHECKPOINT,
    checkpoints: Collection[tuple[float, float]] = (),
) -> dict[str, Result]:
    """Series or `Failure` per `cache_key` of each `(lat, lon)`; duplicates are fetched once,
    and a point another request is fetching is waited for, not fetched again.

    Each chunk leaves free the calls `checkpoints` still need (`quota.reserve`), counted
    when it is reserved. A heatmap chunk is cut to the calls that fit, keeping its first
    points: the caller sends the points that matter most first.

    Raises `SearchDeadlineExceeded` when the deadline runs out; no other upstream error
    escapes.
    """
    wanted = {cache_key(lat, lon): (_round(lat), _round(lon)) for lat, lon in points}
    shared = {}
    pending = []
    # One step under the quota lock: every reservation sees the ones before it and the
    # points they put in flight, so held-back calls are never also counted as spent. The
    # cache is read under it too: a landing chunk is cached before it leaves `_inflight`
    # under this lock, so each point here is cached or in flight, never neither.
    with quota.lock:
        results: dict[str, Result] = cache.get_many(list(wanted))
        misses = []
        for key in wanted:
            if key in _inflight:
                shared[key] = _inflight[key]
            elif key not in results:
                misses.append(key)
        for i in range(0, len(misses), open_meteo.MAX_POINTS_PER_CALL):
            chunk = misses[i : i + open_meteo.MAX_POINTS_PER_CALL]
            held_back = len(unfetched(checkpoints)) if checkpoints else 0
            if priority is Priority.HEATMAP:
                granted = quota.reserve_up_to(len(chunk), priority.value, held_back)
            else:
                granted = len(chunk) if quota.reserve(len(chunk), priority.value) else 0
            results.update(dict.fromkeys(chunk[granted:], Failure("quota")))
            if not granted:
                continue
            sent = chunk[:granted]
            future = _pool.submit(_fetch_chunk, [wanted[k] for k in sent], deadline)
            _inflight.update({key: (future, k) for k, key in enumerate(sent)})
            future.add_done_callback(lambda done, sent=sent: _land(sent, done))
            pending.append((sent, future))
    for sent, future in pending:
        results.update(zip(sent, future.result(), strict=True))
        # Before returning: the done callback may run a moment after result() does.
        _land(sent, future)
    for key, (future, index) in shared.items():
        results[key] = _shared(future, index, deadline)
    return results
