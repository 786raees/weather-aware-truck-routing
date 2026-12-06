"""Geoapify place autocomplete, limited to the contiguous United States (A-08, ARCHITECTURE §2.3).

The request filter keeps Geoapify to the US and the lower-48 rectangle; results that still
fall outside either (Hawaii, Alaska, Canada inside the rectangle) are dropped here too.
"""

from dataclasses import dataclass
from typing import Any, Final

from django.conf import settings

from truckwx.clients import http
from truckwx.clients.errors import UpstreamBadResponse
from truckwx.services.deadline import Deadline

UPSTREAM: Final = "geocoding"
MAX_RESULTS: Final = 5
# Lower-48 bounding box: west, south, east, north (degrees).
WEST, SOUTH, EAST, NORTH = -124.85, 24.40, -66.88, 49.39
PARAMS: Final = {
    "filter": f"countrycode:us|rect:{WEST},{SOUTH},{EAST},{NORTH}",
    "limit": str(MAX_RESULTS),
    "format": "json",
}
COUNTRY_SUFFIX: Final = ", United States of America"

_client = http.make_client()


@dataclass(frozen=True, slots=True)
class Place:
    id: str
    label: str  # "Dallas, TX, USA"
    name: str
    region: str  # state code, "TX"
    lat: float
    lon: float


def _place(result: Any) -> Place | None:  # noqa: ANN401 - untrusted JSON, checked here
    lat, lon = float(result["lat"]), float(result["lon"])
    if result.get("country_code") != "us" or not (SOUTH <= lat <= NORTH and WEST <= lon <= EAST):
        return None
    return Place(
        id=f"geoapify:{result['place_id']}",
        label=f"{result['formatted'].removesuffix(COUNTRY_SUFFIX)}, USA",
        name=result.get("name") or result["address_line1"],  # street addresses have no name
        region=result.get("state_code", ""),
        lat=lat,
        lon=lon,
    )


def autocomplete(text: str, deadline: Deadline) -> list[Place]:
    """Up to 5 lower-48 places matching `text`, in Geoapify's order.

    Raises the typed errors from `clients/errors.py` or `SearchDeadlineExceeded`.
    """
    response = http.request(
        _client,
        "GET",
        f"{settings.GEOAPIFY_BASE_URL}/v1/geocode/autocomplete",
        upstream=UPSTREAM,
        deadline=deadline,
        params={"text": text, **PARAMS, "apiKey": settings.GEOAPIFY_API_KEY},
    )
    # Never the body or URL in the message: the URL carries the key.
    if response.status_code != 200:
        raise UpstreamBadResponse(UPSTREAM, f"answered {response.status_code}")
    try:
        places = (_place(result) for result in response.json()["results"])
        return [place for place in places if place is not None][:MAX_RESULTS]
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise UpstreamBadResponse(UPSTREAM, f"malformed autocomplete: {exc!r}") from exc
