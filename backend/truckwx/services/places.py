"""Place search: normalise the query, serve the 24 h cache, add each place's IANA timezone.

The timezone is looked up from the coordinates (ARCHITECTURE §2.6) because the trip's
departure time is read in the origin's zone (FR-02, A-12).
"""

import hashlib
from dataclasses import asdict
from typing import Any, Final

from django.core.cache import cache
from timezonefinder import TimezoneFinder

from truckwx.clients import geoapify
from truckwx.clients.errors import UpstreamTimeout
from truckwx.services.deadline import Deadline, SearchDeadlineExceeded

CACHE_TTL_S: Final = 24 * 60 * 60  # NFR-R2

# About a second to load the boundaries, so once per process; each lookup is then microseconds.
_finder = TimezoneFinder(in_memory=True)


def normalise(query: str) -> str:
    """Case and runs of whitespace do not change the answer, so they do not change the key."""
    return " ".join(query.split()).casefold()


def cache_key(query: str) -> str:
    return f"geo:v1:{hashlib.sha1(normalise(query).encode()).hexdigest()}"


def search(query: str, deadline: Deadline) -> list[dict[str, Any]]:
    """Up to 5 lower-48 places for `query`, each with `timezone`, as API-ready dicts.

    Raises the typed errors from `clients/errors.py`; a spent `deadline` is an
    `UpstreamTimeout`, since the geocoding call is the only thing it covers.
    """
    key = cache_key(query)
    cached: list[dict[str, Any]] | None = cache.get(key)
    if cached is not None:
        return cached
    try:
        places = geoapify.autocomplete(normalise(query), deadline)
    except SearchDeadlineExceeded as exc:
        raise UpstreamTimeout(geoapify.UPSTREAM, "geocoding outlasted its deadline") from exc
    results = []
    for place in places:
        timezone = _finder.timezone_at(lng=place.lon, lat=place.lat)
        if timezone is not None:  # never on land in the lower 48; such a place can't be used
            results.append({**asdict(place), "timezone": timezone})
    cache.set(key, results, CACHE_TTL_S)
    return results
