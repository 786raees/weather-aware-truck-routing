"""Hourly forecasts for many points: dedupe, cache, batch, limit concurrency, guard the quota.

A chunk that fails (timeout, 5xx, bad response, quota) marks only its own points as
`Failure`; the caller turns those into UNKNOWN checkpoints (FR-11, NFR-R3).
"""

import threading
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from enum import Enum
from typing import Final, Literal

from django.core.cache import cache

from truckwx.clients import open_meteo
from truckwx.clients.errors import UpstreamError, UpstreamRateLimited
from truckwx.domain.forecast import HourlySeries
from truckwx.domain.units import SECONDS_PER_MINUTE
from truckwx.services import quota
from truckwx.services.deadline import Deadline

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


def _round(degrees: float) -> float:
    return round(degrees, 2) + 0.0  # + 0.0 turns -0.0 into 0.0, so it cannot make a second key


def cache_key(lat: float, lon: float) -> str:
    """Points within about 1 km share a key (0.01°, finer than every model's grid)."""
    return f"wx:v1:{_round(lat):.2f},{_round(lon):.2f}"


def _held(key: str) -> str:
    return f"held:{key}"  # a chunk holding this point has its calls reserved and is in flight


def unfetched(points: Iterable[tuple[float, float]]) -> set[str]:
    """`cache_key`s of `points` that would cost a call: neither cached nor being fetched."""
    keys = {cache_key(lat, lon) for lat, lon in points}
    known = cache.get_many([*keys, *map(_held, keys)])
    return {key for key in keys if key not in known and _held(key) not in known}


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
    held_back: int = 0,
) -> dict[str, Result]:
    """Series or `Failure` per `cache_key` of each `(lat, lon)`; duplicates are fetched once.

    Each chunk must leave `held_back` calls free for checkpoints (`quota.reserve`).

    Raises `SearchDeadlineExceeded` when the deadline runs out; no other upstream error
    escapes.
    """
    wanted = {cache_key(lat, lon): (_round(lat), _round(lon)) for lat, lon in points}
    results: dict[str, Result] = cache.get_many(list(wanted))
    misses = [key for key in wanted if key not in results]
    pending = []
    for i in range(0, len(misses), open_meteo.MAX_POINTS_PER_CALL):
        chunk = misses[i : i + open_meteo.MAX_POINTS_PER_CALL]
        # Reserved here, in request order, so a caller's earlier chunks get the budget first.
        if quota.reserve(len(chunk), priority.value, held_back):
            cache.set_many(dict.fromkeys(map(_held, chunk), True), timeout=SECONDS_PER_MINUTE)
            pending.append(
                (chunk, _pool.submit(_fetch_chunk, [wanted[k] for k in chunk], deadline))
            )
        else:
            results.update(dict.fromkeys(chunk, Failure("quota")))
    for chunk, future in pending:
        fetched = dict(zip(chunk, future.result(), strict=True))
        cache.set_many(
            {key: value for key, value in fetched.items() if isinstance(value, HourlySeries)},
            timeout=CACHE_TTL_S,
        )
        cache.delete_many([_held(key) for key in chunk])
        results.update(fetched)
    return results
