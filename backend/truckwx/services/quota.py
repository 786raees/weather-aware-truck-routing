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

from truckwx.domain.units import SECONDS_PER_DAY, SECONDS_PER_HOUR, SECONDS_PER_MINUTE

# window name -> (seconds, free-tier calls allowed in it)
WINDOWS: Final = {
    "m": (SECONDS_PER_MINUTE, 600),
    "h": (SECONDS_PER_HOUR, 5_000),
    "d": (SECONDS_PER_DAY, 10_000),
}
CHECKPOINT_THRESHOLD: Final = 0.9  # 10% safety margin
HEATMAP_THRESHOLD: Final = 0.7  # the map layer yields to the recommendation's checkpoints

_lock = threading.Lock()  # check-then-add across three counters must be one step


def _key(name: str, seconds: int, now: float) -> str:
    # Fixed windows: a burst across a boundary can pass twice a window's share (1,080 calls
    # around a minute mark); the worst outcome is an upstream 429, which only makes that
    # chunk's points Failure("quota"), so a sliding window is not worth the extra state.
    return f"quota:om:{name}:{int(now // seconds)}"


def _cap(limit: int, threshold: float, held_back: int) -> float:
    # `held_back` calls stay free under the checkpoints' own share (ADR-07).
    share = limit * threshold
    return min(share, limit * CHECKPOINT_THRESHOLD - held_back) if held_back else share


def _fits(spent: int, calls: int, limit: int, threshold: float, held_back: int) -> bool:
    return spent + calls <= _cap(limit, threshold, held_back)


def reserve(calls: int, threshold: float, held_back: int = 0) -> bool:
    """Count `calls` against every window and return True, or count nothing and return False.

    The calls must fit under `threshold` of each window and leave `held_back` calls for
    checkpoints under theirs. A paid key (`OPEN_METEO_API_KEY`) has no per-window caps, so
    it always passes.
    """
    if settings.OPEN_METEO_API_KEY:
        return True
    now = time.time()
    keys = {
        _key(name, seconds, now): (seconds, limit) for name, (seconds, limit) in WINDOWS.items()
    }
    with _lock:
        spent = cache.get_many(list(keys))
        if not all(
            _fits(spent.get(key, 0), calls, limit, threshold, held_back)
            for key, (_, limit) in keys.items()
        ):
            return False
        for key, (seconds, _) in keys.items():
            cache.set(key, spent.get(key, 0) + calls, timeout=seconds)
    return True


def room(threshold: float, held_back: int = 0) -> dict[str, float]:
    """Calls `reserve(..., threshold, held_back)` would pass now, per window name.

    Unlimited (`math.inf`) with a paid key. Read without reserving: another caller may take
    some before this one reserves, and `reserve` then refuses those chunks.
    """
    if settings.OPEN_METEO_API_KEY:
        return dict.fromkeys(WINDOWS, math.inf)
    now = time.time()
    spent = cache.get_many([_key(name, seconds, now) for name, (seconds, _) in WINDOWS.items()])
    return {
        name: max(
            0,
            math.floor(_cap(limit, threshold, held_back) - spent.get(_key(name, seconds, now), 0)),
        )
        for name, (seconds, limit) in WINDOWS.items()
    }


def wait_s(calls: int, threshold: float, held_back: int = 0) -> int:
    """Seconds until every window too full for `calls` (as `reserve` sees it) has rolled over.

    When none is (the upstream itself answered 429), the minute window's rollover: the free
    tier's tightest limit is per minute.
    """
    now = time.time()
    spent = cache.get_many([_key(name, seconds, now) for name, (seconds, _) in WINDOWS.items()])
    full = [
        seconds
        for name, (seconds, limit) in WINDOWS.items()
        if not settings.OPEN_METEO_API_KEY
        and not _fits(spent.get(_key(name, seconds, now), 0), calls, limit, threshold, held_back)
    ]
    return max(math.ceil(seconds - now % seconds) for seconds in full or [SECONDS_PER_MINUTE])
