"""Whole-search scenarios: hand-built TomTom routes and edited recorded Open-Meteo series.

The routes follow TomTom's schema (`tests/clients/tomtom_data.py`) along hand-drawn
corridors through real towns; TomTom's terms forbid committing real results. The weather
is the recorded Open-Meteo response of the nearest of its three cities, with every hour
of a point inside a zone replaced, so each scenario has the risk it is named after.

`mocked_upstreams(scenario)` answers TomTom and Open-Meteo at the httpx transport, so the
real clients, services and views run. The API tests and `manage.py export_api_fixtures`
both use it.
"""

import copy
import itertools
import math
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import httpx
import respx

from tests.clients.open_meteo_data import FORECAST_URL, RECORDED, form
from tests.clients.tomtom_data import NO_ROUTE_BODY, URL_PATTERN, body, route
from tests.domain.routes import MILES_PER_DEGREE_LAT
from truckwx.domain.thresholds import DEFAULT_INTERVAL_MI
from truckwx.services import routes as routes_service

# The frozen "now" of every scenario: 30 min before the 08:00 CST departure. The recorded
# series run from 2026-12-06 00:00 UTC for 8 days, so every ETA here has a forecast.
NOW: Final = datetime(2026, 12, 8, 13, 30, tzinfo=UTC)
DEPARTURE: Final = "2026-12-08T08:00:00-06:00"
TIMEZONE: Final = "America/Chicago"
LOAD_LB: Final = 42_000
INTERVAL_MI: Final = DEFAULT_INTERVAL_MI
STEP_MI: Final = 0.5  # vertex spacing before simplification
# Real roads are not straight: a gentle sideways wave keeps a realistic vertex count after
# the 30 m simplification.
WAVE_DEG: Final = 0.002
WAVE_MI: Final = 7.0

LatLon = tuple[float, float]

DALLAS: Final = (32.7767, -96.7970)
DENVER: Final = (39.7392, -104.9903)
AMARILLO: Final = (35.2220, -101.8313)
WICHITA_FALLS: Final = (33.9137, -98.4934)
# Route A: US-287 through Amarillo, then north across the Oklahoma panhandle to I-70.
VIA_LIMON: Final = (
    DALLAS,
    WICHITA_FALLS,
    (34.4265, -100.2040),  # Childress
    AMARILLO,
    (35.8656, -101.9732),  # Dumas
    (36.7292, -102.5132),  # Boise City
    (38.0872, -102.6208),  # Lamar
    (39.2639, -103.6922),  # Limon
    DENVER,
)
# Route B: I-35 and I-70 through Oklahoma City, Wichita and Salina.
VIA_SALINA: Final = (
    DALLAS,
    (35.4676, -97.5164),  # Oklahoma City
    (37.6872, -97.3301),  # Wichita
    (38.8403, -97.6114),  # Salina
    (38.8792, -99.3268),  # Hays
    (39.3958, -101.0524),  # Colby
    (39.2639, -103.6922),  # Limon
    DENVER,
)
# Route C: US-287 to Amarillo, then US-87 and I-25 over Raton Pass.
VIA_RATON: Final = (
    DALLAS,
    WICHITA_FALLS,
    (34.4265, -100.2040),  # Childress
    AMARILLO,
    (36.0595, -102.5132),  # Dalhart
    (36.4517, -103.1841),  # Clayton
    (36.9034, -104.4391),  # Raton
    (38.2544, -104.6091),  # Pueblo
    (38.8339, -104.8214),  # Colorado Springs
    DENVER,
)
# A 605 mi trip (26 checkpoints at 25 mi): Denver to Kansas City.
KANSAS_CITY: Final = (39.0997, -94.5786)
VIA_I70: Final = (
    DENVER,
    (39.2639, -103.6922),  # Limon
    (39.3061, -102.2694),  # Burlington
    (39.3958, -101.0524),  # Colby
    (39.0228, -99.8790),  # WaKeeney
    (38.8792, -99.3268),  # Hays
    (38.3645, -98.7648),  # Great Bend
    (38.8403, -97.6114),  # Salina
    (38.9172, -97.2139),  # Abilene
    (39.0286, -96.8314),  # Junction City
    (39.0473, -95.6752),  # Topeka
    (38.9717, -95.2353),  # Lawrence
    KANSAS_CITY,
)
VIA_US36: Final = (
    DENVER,
    (39.7686, -102.2577),  # Yuma
    (39.8222, -100.5338),  # Oberlin
    (39.8333, -98.5500),  # Smith Center
    (39.7656, -96.5181),  # Marysville
    (39.7675, -94.8467),  # St. Joseph
    KANSAS_CITY,
)
VIA_US50: Final = (
    DENVER,
    (38.2544, -104.6091),  # Pueblo
    (38.0872, -102.6208),  # Lamar
    (37.9717, -100.8727),  # Garden City
    (37.7528, -100.0171),  # Dodge City
    (37.6872, -97.3301),  # Wichita
    (38.4039, -96.1817),  # Emporia
    KANSAS_CITY,
)
# More than 48 h of driving: Seattle to Miami.
SEATTLE: Final = (47.6062, -122.3321)
MIAMI: Final = (25.7617, -80.1918)
VIA_ST_LOUIS: Final = (
    SEATTLE,
    (43.6150, -116.2023),  # Boise
    (40.7608, -111.8910),  # Salt Lake City
    (41.1400, -104.8202),  # Cheyenne
    DENVER,
    (39.0997, -94.5786),  # Kansas City
    (38.6270, -90.1994),  # St. Louis
    (36.1627, -86.7816),  # Nashville
    (33.7490, -84.3880),  # Atlanta
    (30.3322, -81.6557),  # Jacksonville
    MIAMI,
)
VIA_DALLAS: Final = (
    SEATTLE,
    (43.6150, -116.2023),  # Boise
    (40.7608, -111.8910),  # Salt Lake City
    (36.1699, -115.1398),  # Las Vegas
    (35.0844, -106.6504),  # Albuquerque
    AMARILLO,
    DALLAS,
    (32.5252, -93.7502),  # Shreveport
    (30.6954, -88.0399),  # Mobile
    (30.4383, -84.2807),  # Tallahassee
    MIAMI,
)
VIA_CHICAGO: Final = (
    SEATTLE,
    (47.6588, -117.4260),  # Spokane
    (45.7833, -108.5007),  # Billings
    (43.5446, -96.7311),  # Sioux Falls
    (41.8781, -87.6298),  # Chicago
    (39.7684, -86.1581),  # Indianapolis
    (36.1627, -86.7816),  # Nashville
    (33.7490, -84.3880),  # Atlanta
    (30.3322, -81.6557),  # Jacksonville
    MIAMI,
)


@dataclass(frozen=True)
class Zone:
    """A lat/lon box whose points get these values (None keeps the recording) at every hour,
    or only in the UTC hours `[start, end)` of `during`.

    `missing` blanks every value instead, as a provider that has no data for the point.
    """

    south: float
    north: float
    west: float
    east: float
    wind_mph: float | None = None
    rain_in_hr: float | None = None
    snow_in_hr: float | None = None
    missing: bool = False
    during: tuple[datetime, datetime] | None = None

    def contains(self, lat: float, lon: float) -> bool:
        return self.south <= lat <= self.north and self.west <= lon <= self.east


@dataclass(frozen=True)
class Corridor:
    waypoints: tuple[LatLon, ...]
    speed_mph: float
    # (road number, from share of the points, to share)
    roads: tuple[tuple[str, float, float], ...]


@dataclass(frozen=True)
class Scenario:
    corridors: tuple[Corridor, ...]
    zones: tuple[Zone, ...] = ()
    # How many corridors the alternatives call returns; via-point calls find no route.
    alternatives: int | None = None
    # The alternatives call fails and each via-point call finds the second corridor, so the
    # search ends with 2 routes and does not know whether a third exists.
    alternatives_down: bool = False
    weather_down: bool = False
    # The trip's zone is the origin's (A-12); the departure is the same instant everywhere.
    timezone: str = TIMEZONE
    departure_at: str = DEPARTURE
    load_lb: int = LOAD_LB
    interval_mi: int = INTERVAL_MI
    trip: tuple[LatLon, LatLon] = field(init=False)

    def __post_init__(self) -> None:
        first = self.corridors[0].waypoints
        object.__setattr__(self, "trip", (first[0], first[-1]))

    def routes_request(self) -> dict[str, Any]:
        (o_lat, o_lon), (d_lat, d_lon) = self.trip
        return {
            "origin": {"lat": o_lat, "lon": o_lon},
            "destination": {"lat": d_lat, "lon": d_lon},
        }

    def heatmap_request(self, routes: list[dict[str, Any]], **changes: Any) -> dict[str, Any]:  # noqa: ANN401
        return self.assessments_request(routes, **changes)  # the same body (§3.5)

    def assessments_request(self, routes: list[dict[str, Any]], **changes: Any) -> dict[str, Any]:  # noqa: ANN401
        return {
            "routes": routes,
            "departure_at": self.departure_at,
            "timezone": self.timezone,
            "load_lb": self.load_lb,
            "interval_mi": self.interval_mi,
            "scenario": None,
            **changes,
        }


def polyline(waypoints: tuple[LatLon, ...]) -> list[tuple[float, float]]:
    """`[lon, lat]` vertices every STEP_MI along straight legs between the waypoints."""
    coords = []
    walked = 0.0
    for (lat0, lon0), (lat1, lon1) in itertools.pairwise(waypoints):
        dy = (lat1 - lat0) * MILES_PER_DEGREE_LAT
        dx = (lon1 - lon0) * MILES_PER_DEGREE_LAT * math.cos(math.radians((lat0 + lat1) / 2))
        steps = max(1, round(math.hypot(dx, dy) / STEP_MI))
        for k in range(steps):
            f = k / steps
            wave = WAVE_DEG * math.sin(2 * math.pi * (walked + f * steps * STEP_MI) / WAVE_MI)
            coords.append((lon0 + f * (lon1 - lon0), lat0 + f * (lat1 - lat0) + wave))
        walked += steps * STEP_MI
    lat, lon = waypoints[-1]
    coords.append((lon, lat))
    return coords


def tomtom_route(corridor: Corridor) -> dict[str, Any]:
    coords = polyline(corridor.waypoints)
    miles = sum(
        math.hypot(
            (b[1] - a[1]) * MILES_PER_DEGREE_LAT,
            (b[0] - a[0]) * MILES_PER_DEGREE_LAT * math.cos(math.radians(a[1])),
        )
        for a, b in itertools.pairwise(coords)
    )
    last = len(coords) - 1
    roads = tuple(
        (number, round(start * last), round(end * last)) for number, start, end in corridor.roads
    )
    return route(coords, miles / corridor.speed_mph * 3600, roads=roads)


def _nearest_recording(lat: float, lon: float) -> dict[str, Any]:
    return min(
        RECORDED, key=lambda loc: (loc["latitude"] - lat) ** 2 + (loc["longitude"] - lon) ** 2
    )


_ALWAYS: Final = (datetime.min.replace(tzinfo=UTC), datetime.max.replace(tzinfo=UTC))


def location(lat: float, lon: float, zones: tuple[Zone, ...]) -> dict[str, Any]:
    """The Open-Meteo answer for one point: the nearest recording, edited by its zones."""
    answer = copy.deepcopy(_nearest_recording(lat, lon))
    answer["latitude"], answer["longitude"] = lat, lon
    hourly = answer["hourly"]
    for zone in zones:
        if not zone.contains(lat, lon):
            continue
        start, end = zone.during or _ALWAYS
        hours = [
            h
            for h, t in enumerate(hourly["time"])
            if start <= datetime.fromtimestamp(t, UTC) < end
        ]
        values: dict[str, float | None] = {}
        if zone.missing:
            values |= dict.fromkeys(
                ("wind_speed_10m", "wind_gusts_10m", "rain", "showers", "snowfall")
            )
        if zone.wind_mph is not None:
            values |= {
                "wind_speed_10m": zone.wind_mph,
                "wind_gusts_10m": round(zone.wind_mph * 1.3, 1),
            }
        if zone.rain_in_hr is not None:
            values |= {"rain": zone.rain_in_hr, "showers": 0.0}
        if zone.snow_in_hr is not None:
            values["snowfall"] = zone.snow_in_hr
        for name, value in values.items():
            for h in hours:
                hourly[name][h] = value
    return answer


def _tomtom(scenario: Scenario, request: httpx.Request) -> httpx.Response:
    locations = re.search(r"calculateRoute/([^/]+)/json", request.url.path)
    assert locations is not None
    if len(locations[1].split(":")) > 2:  # a via-point call
        if scenario.alternatives_down:
            return httpx.Response(200, json=body(tomtom_route(scenario.corridors[1])))
        return httpx.Response(400, json=NO_ROUTE_BODY)
    wanted = int(parse_qs(urlsplit(str(request.url)).query)["maxAlternatives"][0]) + 1
    if wanted > 1 and scenario.alternatives_down:
        return httpx.Response(503, json={"error": "Recorded outage"})
    count = min(wanted, scenario.alternatives or len(scenario.corridors))
    return httpx.Response(200, json=body(*map(tomtom_route, scenario.corridors[:count])))


def _open_meteo(scenario: Scenario, request: httpx.Request) -> httpx.Response:
    if scenario.weather_down:
        return httpx.Response(400, json={"error": True, "reason": "Recorded outage"})
    fields = form(request)
    lats = [float(v) for v in fields["latitude"].split(",")]
    lons = [float(v) for v in fields["longitude"].split(",")]
    answers = [location(lat, lon, scenario.zones) for lat, lon in zip(lats, lons, strict=True)]
    return httpx.Response(200, json=answers if len(answers) > 1 else answers[0])


# The mocks answer at once, but on a busy machine preparing a 3,000 mi route can outlast the
# 2.7 s routes budget, which would change the answer: a scenario must not depend on speed.
NO_BUDGET_S: Final = 60.0


@contextmanager
def mocked_upstreams(scenario: Scenario) -> Iterator[respx.MockRouter]:
    """TomTom and Open-Meteo answer for `scenario`; any other request fails the test."""
    with (
        respx.mock(assert_all_called=False) as router,
        mock.patch.object(routes_service, "ROUTES_BUDGET_S", NO_BUDGET_S),
        mock.patch.object(routes_service, "ROUTES_GRACE_CAP_S", NO_BUDGET_S),
    ):
        router.get(url__regex=URL_PATTERN, name="tomtom").mock(
            side_effect=lambda request: _tomtom(scenario, request)
        )
        router.post(FORECAST_URL, name="open_meteo").mock(
            side_effect=lambda request: _open_meteo(scenario, request)
        )
        yield router


US287_N = ("US-287 N", 0.0, 0.55)
DALLAS_DENVER: Final = (
    Corridor(VIA_LIMON, 61.0, (US287_N, ("I-70 W", 0.9, 1.0))),
    Corridor(VIA_SALINA, 66.0, (("I-35 N", 0.0, 0.35), ("I-70 W", 0.45, 1.0))),
    Corridor(VIA_RATON, 60.0, (("US-287 N", 0.0, 0.4), ("I-25 N", 0.65, 1.0))),
)
DENVER_KANSAS_CITY: Final = (
    Corridor(VIA_I70, 66.0, (("I-70 E", 0.0, 1.0),)),
    Corridor(VIA_US36, 58.0, (("US-36 E", 0.0, 0.9),)),
    Corridor(VIA_US50, 60.0, (("US-50 E", 0.0, 0.7), ("I-35 N", 0.75, 1.0))),
)
SEATTLE_MIAMI: Final = (
    Corridor(VIA_ST_LOUIS, 62.0, (("I-84 E", 0.05, 0.2), ("I-75 S", 0.75, 0.9))),
    Corridor(VIA_DALLAS, 62.0, (("I-15 S", 0.15, 0.3), ("I-10 E", 0.8, 0.95))),
    Corridor(VIA_CHICAGO, 61.0, (("I-90 E", 0.05, 0.45), ("I-75 S", 0.7, 0.9))),
)

# Dallas -> Denver weather. Route labels follow travel time: A via Limon, B via Raton Pass,
# C via Salina.
# Wind 40 mph is High; with the 42,000 lb load it is Severe (load rule), east of Amarillo,
# where routes A and B run together.
AMARILLO_WIND: Final = Zone(35.0, 35.2, -101.7, -101.5, wind_mph=40.0)
RATON_SNOW: Final = Zone(36.8, 37.3, -104.6, -104.2, snow_in_hr=1.2)  # High on B
OKLAHOMA_RAIN: Final = Zone(35.5, 36.0, -97.6, -97.3, rain_in_hr=0.3)  # High on C
KANSAS_WIND: Final = Zone(38.8, 39.4, -101.0, -98.0, wind_mph=28.0)  # Moderate on C
PLAINS_WIND: Final = Zone(37.4, 38.5, -103.0, -102.4, wind_mph=30.0)  # Moderate on A
BOISE_CITY_GAP: Final = Zone(37.0, 37.2, -102.6, -102.5, missing=True)  # one UNKNOWN on A
# 47.2 mph at one heatmap lattice node north-east of Amarillo, off every route: Severe, and
# No Travel with the 42,000 lb load (FR-19 AC). The box holds that node and no checkpoint.
GUSTY_NODE: Final = (35.5, -101.5)
CANADIAN_RIVER_WIND: Final = Zone(35.49, 35.51, -101.51, -101.49, wind_mph=47.2)
# Snow passing one heatmap node north of Amarillo, off every route and away from the other
# zones: High in the slots departure + 6 h to + 17 h and lighter before and after, so
# scrubbing the slider changes its colour. Open-Meteo's snowfall at T is the hour ending at
# T, so the slots 20:00-08:00 UTC take the values 21:00-09:00. The box holds that node and
# no checkpoint.
PASSING_SNOW_NODE: Final = (36.5, -102.0)
PASSING_SNOW: Final = Zone(
    36.49,
    36.51,
    -102.01,
    -101.99,
    snow_in_hr=1.2,
    during=(datetime(2026, 12, 8, 21, tzinfo=UTC), datetime(2026, 12, 9, 9, tzinfo=UTC)),
)
REFERENCE_ZONES: Final = (
    AMARILLO_WIND,
    RATON_SNOW,
    OKLAHOMA_RAIN,
    KANSAS_WIND,
    PLAINS_WIND,
    BOISE_CITY_GAP,
    CANADIAN_RIVER_WIND,
    PASSING_SNOW,
)
# Every route ends on the Denver approach: 58 mph there is No Travel for any load.
DENVER_GALE: Final = Zone(39.25, 39.8, -105.1, -103.4, wind_mph=58.0)
# Six checkpoints of route C (150 of its 836 mi, about 18%) have no forecast.
KANSAS_GAP: Final = Zone(38.8, 39.2, -100.4, -98.0, missing=True)
# Three checkpoints of route A of Denver -> Kansas City, west of Colby, have no forecast.
I70_GAP: Final = Zone(39.25, 39.45, -102.6, -101.2, missing=True)

SCENARIOS: Final = {
    "reference": Scenario(DALLAS_DENVER, REFERENCE_ZONES),
    "all_no_travel": Scenario(DALLAS_DENVER, (*REFERENCE_ZONES, DENVER_GALE)),
    "partial": Scenario(
        DENVER_KANSAS_CITY,
        (I70_GAP,),
        timezone="America/Denver",
        departure_at="2026-12-08T07:00:00-07:00",
    ),
    "withheld": Scenario(DALLAS_DENVER, weather_down=True),
    "fewer_routes": Scenario(DALLAS_DENVER, REFERENCE_ZONES, alternatives=2),
    "fewer_routes_in_time": Scenario(DALLAS_DENVER, REFERENCE_ZONES, alternatives_down=True),
    "low_confidence": Scenario(DALLAS_DENVER, (*REFERENCE_ZONES, KANSAS_GAP)),
    "long_trip": Scenario(
        SEATTLE_MIAMI, timezone="America/Los_Angeles", departure_at="2026-12-08T06:00:00-08:00"
    ),
}
