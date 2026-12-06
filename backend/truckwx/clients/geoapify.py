"""Geoapify place autocomplete, limited to the contiguous United States (A-08, ARCHITECTURE §2.3).

The request keeps Geoapify to the US; the lower-48 rectangle is applied here, not upstream
(see PARAMS), together with dropping whole states and countries, which are not a place to
drive to.
"""

import logging
from collections import Counter
from dataclasses import dataclass, replace
from typing import Any, Final

from django.conf import settings

from truckwx.clients import http
from truckwx.clients.errors import UpstreamBadResponse
from truckwx.services.deadline import PLACES_ATTEMPT_TIMEOUT_S, Deadline

UPSTREAM: Final = "geocoding"
MAX_RESULTS: Final = 5
# Asked for upstream: room for the Alaska, Hawaii and duplicate results dropped here.
CANDIDATES: Final = 8
# Lower-48 bounding box: west, south, east, north (degrees). Checked here, not sent as a
# filter: with `rect:` Geoapify took 8-10 s on street addresses ("100 main st"), against
# about 1 s with the country filter alone (measured 2026-12-06).
WEST, SOUTH, EAST, NORTH = -124.85, 24.40, -66.88, 49.39
PARAMS: Final = {"filter": "countrycode:us", "limit": str(CANDIDATES), "format": "json"}
# Parts of a city: Geoapify's `name` can be the parent city ("New York" for Brooklyn), and
# then their own name is the field named after the type (`suburb`, `district`). Otherwise
# `name` wins: Detroit's West Virginia Park has "New Center" as its `suburb`.
SUB_AREA_TYPES: Final = frozenset({"suburb", "district"})
# Geoapify `result_type`s that name a settlement or area: labelled "{title}, {state}".
AREA_TYPES: Final = frozenset({"city", "county"}) | SUB_AREA_TYPES
# A state's or country's centroid is not a trip end.
DROPPED_TYPES: Final = frozenset({"state", "country"})

logger = logging.getLogger(__name__)
_client = http.make_client()


@dataclass(frozen=True, slots=True)
class Place:
    id: str
    label: str  # "Dallas, TX, USA"
    name: str
    region: str  # state code, "TX"
    lat: float
    lon: float


def _title(result: Any) -> str:  # noqa: ANN401 - untrusted JSON
    """The place's own name: "Brooklyn", "Chicago", "1600 Pennsylvania Avenue"."""
    kind = result.get("result_type")
    if kind in SUB_AREA_TYPES:
        name = result.get("name")
        if name and name != result.get("city"):
            return name
        return result.get(kind) or result["address_line1"]
    if kind == "county":  # `name` is "Dallas" for Dallas County: told apart from the city
        return result.get("address_line1") or f"{result['name']} County"
    if kind in AREA_TYPES:
        return result.get("name") or result["address_line1"]
    return result["address_line1"]  # street addresses have no `name`


def _label(result: Any, detailed: bool = False) -> str:  # noqa: ANN401 - untrusted JSON
    """ "Dallas, TX, USA"; `detailed` adds what tells same-named results apart."""
    # `formatted` can lead with a township or hide the place's own name
    # ("South Chicago Township, Chicago, IL"; "San Diego, CA" for Tijuana River Valley).
    title, state = _title(result), result.get("state_code")
    if result.get("result_type") in AREA_TYPES:
        county = result.get("county") if detailed and result["result_type"] != "county" else None
        parts = [title, county, state]
    else:  # an address or a point of interest: "1600 Pennsylvania Avenue, Orlando, FL"
        street = result.get("street") if detailed else None
        if detailed and (not street or street in title):  # the title already names the street
            street = None
            postcode = result.get("postcode")
            if postcode:
                state = f"{state} {postcode}" if state else postcode
        locality = result.get("city") or result.get("county")  # rural addresses have no city
        parts = [title, street, locality, state]
    kept: list[str] = []
    for part in parts:
        if part and part not in kept:  # "Old Boston, Old Boston, TX" -> "Old Boston, TX"
            kept.append(part)
    return ", ".join([*kept, "USA"])


def _place(result: Any) -> Place | None:  # noqa: ANN401 - untrusted JSON, checked here
    lat, lon = float(result["lat"]), float(result["lon"])
    if (
        result.get("country_code") != "us"
        or result.get("result_type") in DROPPED_TYPES
        or not (SOUTH <= lat <= NORTH and WEST <= lon <= EAST)
    ):
        return None
    return Place(
        id=f"geoapify:{result['place_id']}",
        label=_label(result),
        name=_title(result),
        region=result.get("state_code", ""),
        lat=lat,
        lon=lon,
    )


def _fetch(text: str, deadline: Deadline, **extra: str) -> list[Any]:
    """Geoapify's raw `results` list for `text`; `extra` adds query parameters."""
    response = http.request(
        _client,
        "GET",
        f"{settings.GEOAPIFY_BASE_URL}/v1/geocode/autocomplete",
        upstream=UPSTREAM,
        deadline=deadline,
        attempt_timeout_s=PLACES_ATTEMPT_TIMEOUT_S,
        params={"text": text, **PARAMS, **extra, "apiKey": settings.GEOAPIFY_API_KEY},
    )
    # Never the body or URL in a message or log line: the URL carries the key.
    if response.status_code != 200:
        raise UpstreamBadResponse(UPSTREAM, f"answered {response.status_code}")
    try:
        results = response.json()["results"]
    except (ValueError, KeyError, TypeError) as exc:
        raise UpstreamBadResponse(UPSTREAM, f"malformed autocomplete: {exc!r}") from exc
    if not isinstance(results, list):
        raise UpstreamBadResponse(UPSTREAM, f"results is a {type(results).__name__}")
    return results


def _places(results: list[Any]) -> list[Place]:
    """Up to 5 distinct lower-48 places from raw results, in Geoapify's order.

    A malformed result is skipped and logged.
    """
    unique: dict[tuple[str, float, float], tuple[Any, Place]] = {}
    for index, result in enumerate(results):
        try:
            place = _place(result)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.warning("skipped malformed geoapify result %d: %r", index, exc)
            continue
        if place is not None:  # Geoapify can list one place twice ("Brooklyn, OH" x2)
            key = (place.label, round(place.lat, 4), round(place.lon, 4))  # about 10 m
            unique.setdefault(key, (result, place))
    clashes = Counter(place.label for _, place in unique.values())
    distinct: dict[str, Place] = {}
    for result, place in unique.values():
        detail = _label(result, detailed=True) if clashes[place.label] > 1 else place.label
        distinct.setdefault(detail, place)  # still alike: the same place to the user, keep one
    left = Counter(place.label for place in distinct.values())
    return [
        replace(place, label=detail) if left[place.label] > 1 else place
        for detail, place in distinct.items()
    ][:MAX_RESULTS]


def autocomplete(text: str, deadline: Deadline) -> list[Place]:
    """Up to 5 lower-48 places matching `text`, in Geoapify's order.

    A malformed result is skipped; only a malformed answer as a whole is an error. Raises the
    typed errors from `clients/errors.py` or `SearchDeadlineExceeded`.
    """
    results = _fetch(text, deadline)
    places = _places(results)
    if len(places) < MAX_RESULTS and any(
        isinstance(r, dict) and r.get("result_type") in DROPPED_TYPES for r in results
    ):
        # "nevada" comes back as the state alone; ask for the places so named (Nevada City).
        # Costs one more credit, only when the state crowded out the places.
        # Only cities that carry the whole query: "new mexico" would add "New, KY".
        named = [
            r
            for r in _fetch(text, deadline, type="city")
            if isinstance(r, dict) and text.lower() in str(r.get("name", "")).lower()
        ]
        places = _places(results + named)
    return places
