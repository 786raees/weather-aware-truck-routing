"""Open-Meteo free-tier call budget (NFR-R5, ARCHITECTURE §2.4).

Each location in a request costs one call. The free tier allows 600 calls a minute, 5,000 an
hour and 10,000 a day per IP; a chunk is sent only when every window stays under its limit
times the caller's threshold, so the API is never the one to refuse us.
"""

import math
import threading
import time
from typing import Final

from django.conf import settings
from django.core.cache import cache

from truckwx.clients.http import RETRY_AFTER_CAP_S
from truckwx.domain.units import SECONDS_PER_DAY, SECONDS_PER_HOUR, SECONDS_PER_MINUTE

# window name -> (seconds, free-tier calls allowed in it)
WINDOWS: Final = {
    "m": (SECONDS_PER_MINUTE, 600),
    "h": (SECONDS_PER_HOUR, 5_000),
    "d": (SECONDS_PER_DAY, 10_000),
}
CHECKPOINT_THRESHOLD: Final = 0.9  # 10% safety margin
HEATMAP_THRESHOLD: Final = 0.7  # the map layer yields to the recommendation's checkpoints

# Check-then-add across three counters must be one step. Reentrant: the weather service
# holds it around a whole batch of reservations, so each one sees the batch before it.
lock = threading.RLock()


def _key(name: str, seconds: int, now: float) -> str:
    # Fixed windows: a burst across a boundary can pass twice a window's share (1,080 calls
    # around a minute mark); the worst outcome is an upstream 429, which only makes that
    # chunk's points Failure("quota"), so a sliding window is not worth the extra state.
    return f"quota:om:{name}:{int(now // seconds)}"


def _keys(now: float) -> dict[str, tuple[str, int, int]]:
    """Window name -> (cache key, seconds, limit)."""
    return {
        name: (_key(name, seconds, now), seconds, limit)
        for name, (seconds, limit) in WINDOWS.items()
    }


def _cap(limit: int, threshold: float, held_back: int) -> float:
    # `held_back` calls stay free under the checkpoints' own share (ADR-07).
    share = limit * threshold
    return min(share, limit * CHECKPOINT_THRESHOLD - held_back) if held_back else share


def _room(now: float, threshold: float, held_back: int) -> dict[str, int]:
    keys = _keys(now)
    spent = cache.get_many([key for key, _, _ in keys.values()])
    return {
        name: max(0, math.floor(_cap(limit, threshold, held_back) - spent.get(key, 0)))
        for name, (key, _, limit) in keys.items()
    }


def _reserve(calls: int, threshold: float, held_back: int, whole: bool) -> int:
    if settings.OPEN_METEO_API_KEY:
        return calls
    now = time.time()
    with lock:
        granted = min(calls, *_room(now, threshold, held_back).values())
        if granted <= 0 or (whole and granted < calls):
            return 0
        keys = _keys(now).values()
        spent = cache.get_many([key for key, _, _ in keys])
        for key, seconds, _ in keys:
            cache.set(key, spent.get(key, 0) + granted, timeout=seconds)
    return granted


def reserve(calls: int, threshold: float, held_back: int = 0) -> bool:
    """Count `calls` against every window and return True, or count nothing and return False.

    The calls must fit under `threshold` of each window and leave `held_back` calls for
    checkpoints under theirs. A paid key (`OPEN_METEO_API_KEY`) has no per-window caps, so
    it always passes.
    """
    return _reserve(calls, threshold, held_back, whole=True) == calls


def reserve_up_to(calls: int, threshold: float, held_back: int = 0) -> int:
    """Count as many of `calls` as fit, as `reserve` judges them, and return how many."""
    return _reserve(calls, threshold, held_back, whole=False)


def room(threshold: float, held_back: int = 0) -> dict[str, float]:
    """Calls `reserve(..., threshold, held_back)` would pass now, per window name.

    Unlimited (`math.inf`) with a paid key. Read without reserving: another caller may take
    some before this one reserves.
    """
    if settings.OPEN_METEO_API_KEY:
        return dict.fromkeys(WINDOWS, math.inf)
    return dict(_room(time.time(), threshold, held_back))


def wait_s(calls: int, threshold: float, held_back: int = 0) -> int:
    """Seconds until every window too full for `calls` (as `reserve` sees it) has rolled over,
    at most `RETRY_AFTER_CAP_S`.

    When none is (the upstream itself answered 429), the minute window's rollover: the free
    tier's tightest limit is per minute.
    """
    now = time.time()
    room_now = _room(now, threshold, held_back)
    full = [
        seconds
        for name, (_, seconds, _) in _keys(now).items()
        if not settings.OPEN_METEO_API_KEY and calls > room_now[name]
    ]
    wait = max(math.ceil(seconds - now % seconds) for seconds in full or [SECONDS_PER_MINUTE])
    return min(RETRY_AFTER_CAP_S, wait)
