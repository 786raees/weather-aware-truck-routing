import base64
import itertools
import math
from datetime import datetime, timedelta, tzinfo
from functools import cache
from typing import Any, Final
from zoneinfo import available_timezones

import numpy.typing as npt
import shapely
from django.utils import timezone
from rest_framework import serializers

from truckwx.api.errors import SamePlace
from truckwx.clients.geoapify import EAST, NORTH, SOUTH, WEST
from truckwx.domain.explain import NO_WEATHER, UNITS, driver_text, shown_weather
from truckwx.domain.forecast import floor_hour_utc
from truckwx.domain.geometry import haversine_mi
from truckwx.domain.recommend import State
from truckwx.domain.risk import Classification, Driver, RiskLevel
from truckwx.domain.summary import round_mi, shown_mi
from truckwx.domain.thresholds import (
    CHECKPOINT_INTERVALS_MI,
    DURATION_TOLERANCE_S,
    LATTICE_ORIGIN_LAT,
    LATTICE_ORIGIN_LON,
    LOAD_MAX_LB,
    LOAD_MIN_LB,
    PERCENT_DECIMALS,
)
from truckwx.domain.units import SECONDS_PER_HOUR
from truckwx.services.assessment import Assessment, RouteAssessment
from truckwx.services.heatmap import Heatmap

SAME_PLACE_MI: Final = 1.0  # closer than this, there is nothing to route (FR-01)
ROUTE_IDS: Final = ("A", "B", "C")
MAX_VERTICES: Final = 10_000
MAX_ROADS: Final = 2
OUTSIDE_LOWER_48: Final = "Must be in the contiguous United States."
# Departure window (PRD A-05): a little in the past for a slow form, up to two days ahead.
DEPARTURE_EARLIEST: Final = timedelta(minutes=15)
DEPARTURE_LATEST: Final = timedelta(hours=48)
WEATHER_ATTRIBUTION: Final = "Weather data by Open-Meteo.com (CC BY 4.0)"
COORD_DECIMALS: Final = 5  # about 1 m, as /routes sends them


class PlacesQuery(serializers.Serializer):
    # Counted after trimming; FR-01 starts suggesting at 3 characters.
    q = serializers.CharField(min_length=3, max_length=100)


def _number(value: object) -> bool:
    # JSON numbers only: bools are ints in Python, and strings must not sneak through.
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


class _JsonNumber(serializers.FloatField):
    """FloatField would accept "39.0" and true; a coordinate must be a JSON number."""

    def to_internal_value(self, data: Any) -> float:  # noqa: ANN401
        if not _number(data):
            raise serializers.ValidationError("Must be a number.")
        return super().to_internal_value(data)


def _coordinate(low: float, high: float) -> serializers.FloatField:
    messages = {"min_value": OUTSIDE_LOWER_48, "max_value": OUTSIDE_LOWER_48}
    return _JsonNumber(min_value=low, max_value=high, error_messages=messages)


class Endpoint(serializers.Serializer):
    """A place picked in the form; FloatField already refuses NaN and infinity."""

    lat = _coordinate(SOUTH, NORTH)
    lon = _coordinate(WEST, EAST)
    label = serializers.CharField(max_length=200, required=False, allow_blank=True)


class RoutesRequest(serializers.Serializer):
    origin = Endpoint()
    destination = Endpoint()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        origin, destination = attrs["origin"], attrs["destination"]
        if (
            haversine_mi((origin["lon"], origin["lat"]), (destination["lon"], destination["lat"]))
            < SAME_PLACE_MI
        ):
            raise SamePlace
        return attrs


class _Coordinates(serializers.Field):
    """`[[lon, lat], ...]`, 2 to 10,000 vertices, checked in one pass (a full set is 30k)."""

    def to_internal_value(self, data: Any) -> list[tuple[float, float]]:  # noqa: ANN401
        if not isinstance(data, list) or not 2 <= len(data) <= MAX_VERTICES:
            raise serializers.ValidationError(
                f"Must be a list of 2 to {MAX_VERTICES:,} [lon, lat] pairs."
            )
        for point in data:
            if not (
                isinstance(point, list)
                and len(point) == 2
                and _number(point[0])
                and _number(point[1])
                and -180 <= point[0] <= 180
                and -90 <= point[1] <= 90
            ):
                raise serializers.ValidationError(f"Invalid [lon, lat] pair: {point!r:.40}.")
        return [(float(lon), float(lat)) for lon, lat in data]

    def to_representation(self, value: Any) -> Any:  # noqa: ANN401
        return value


class _CumS(serializers.Field):
    """Seconds from the origin per vertex: finite, starting at 0, never decreasing."""

    def to_internal_value(self, data: Any) -> list[float]:  # noqa: ANN401
        if not (isinstance(data, list) and data and all(map(_number, data))):
            raise serializers.ValidationError("Must be a non-empty list of numbers.")
        if data[0] != 0 or any(b < a for a, b in itertools.pairwise(data)):
            raise serializers.ValidationError("Must start at 0 and never decrease.")
        return [float(s) for s in data]

    def to_representation(self, value: Any) -> Any:  # noqa: ANN401
        return value


class RouteSerializer(serializers.Serializer):
    """One route exactly as `/routes` returned it (ARCHITECTURE §3.3)."""

    id = serializers.ChoiceField(choices=ROUTE_IDS)
    roads = serializers.ListField(child=serializers.CharField(max_length=40), max_length=MAX_ROADS)
    length_mi = serializers.FloatField(min_value=0.1, max_value=10_000)
    duration_s = serializers.FloatField(min_value=0, max_value=30 * 24 * 3600)
    coordinates = _Coordinates()
    cum_s = _CumS()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if len(attrs["cum_s"]) != len(attrs["coordinates"]):
            raise serializers.ValidationError({"cum_s": "Must have one value per coordinate."})
        # The last vertex's time is the arrival (FR-07), as the domain requires.
        if abs(attrs["cum_s"][-1] - attrs["duration_s"]) > DURATION_TOLERANCE_S:
            raise serializers.ValidationError({"cum_s": "Must end at duration_s."})
        return attrs


class RouteSetSerializer(serializers.Serializer):
    """The route set the browser sends back to `/assessments` and `/heatmap` (ADR-04).

    Together with the 2 MB body cap (`api/parsers.py`), this bounds the work a request can
    ask for: at most 3 routes of at most 10,000 vertices.
    """

    routes = RouteSerializer(many=True, min_length=1, max_length=len(ROUTE_IDS))

    def validate_routes(self, routes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if len({route["id"] for route in routes}) != len(routes):
            raise serializers.ValidationError("Route ids must be unique.")
        return routes


class _Departure(serializers.Field):
    """An ISO 8601 instant with its offset, from 15 min ago to 48 h ahead (FR-02, A-05).

    DRF's DateTimeField would read a naive value in the server's zone instead of refusing it.
    """

    def to_internal_value(self, data: Any) -> datetime:  # noqa: ANN401
        try:
            value = datetime.fromisoformat(data)
        except (TypeError, ValueError):
            raise serializers.ValidationError(
                "Must be an ISO 8601 date and time, e.g. 2026-12-08T08:00:00-06:00."
            ) from None
        if value.utcoffset() is None:
            raise serializers.ValidationError("Must include a UTC offset, e.g. -06:00.")
        now = timezone.now()
        if not now - DEPARTURE_EARLIEST <= value <= now + DEPARTURE_LATEST:
            raise serializers.ValidationError(
                "Must be between 15 minutes ago and 48 hours from now."
            )
        return value

    def to_representation(self, value: Any) -> Any:  # noqa: ANN401
        return value


@cache
def _zones() -> frozenset[str]:
    # Read once: the list only changes with a tzdata upgrade, which means a new deploy.
    return frozenset(available_timezones())


class _JsonInt(serializers.IntegerField):
    """IntegerField would accept "42000", 4.0 and true; this takes a JSON integer only."""

    def to_internal_value(self, data: Any) -> int:  # noqa: ANN401
        if not isinstance(data, int) or isinstance(data, bool):
            self.fail("invalid")
        return super().to_internal_value(data)


class _TripRequest(RouteSetSerializer):
    """The route set, the trip it is scored for and the checkpoint spacing, as `/assessments`
    and `/heatmap` take them."""

    departure_at = _Departure()
    timezone = serializers.CharField()
    load_lb = _JsonInt(
        min_value=LOAD_MIN_LB,
        max_value=LOAD_MAX_LB,
        error_messages={
            "invalid": "Must be a whole number of pounds.",
            "min_value": f"Must be {LOAD_MIN_LB} to {LOAD_MAX_LB:,} lb.",
            "max_value": f"Must be {LOAD_MIN_LB} to {LOAD_MAX_LB:,} lb.",
        },
    )
    # The recorded scenario arrives with STORY-19; until then only live weather exists.
    scenario = serializers.ChoiceField(choices=[], allow_null=True, required=False, default=None)
    interval_mi = _JsonInt(error_messages={"invalid": "Must be a whole number of miles."})

    def validate_routes(self, routes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        routes = super().validate_routes(routes)
        # The explanation calls the routes A, B, C by position, so they must be in that order.
        if [route["id"] for route in routes] != list(ROUTE_IDS[: len(routes)]):
            raise serializers.ValidationError("Routes must be A, B, C in order, as sent.")
        for route in routes:
            if len(set(route["coordinates"])) < 2:  # a route of one point has no miles
                raise serializers.ValidationError(f"Route {route['id']} has no length.")
        return routes

    def validate_interval_mi(self, value: int) -> int:
        if value not in CHECKPOINT_INTERVALS_MI:
            choices = ", ".join(map(str, CHECKPOINT_INTERVALS_MI))
            raise serializers.ValidationError(f"Must be one of {choices} mi.")
        return value

    def validate_timezone(self, value: str) -> str:
        # The trip zone is the origin's (A-12), and every lower-48 origin is in an America/ zone.
        if not value.startswith("America/") or value not in _zones():
            raise serializers.ValidationError(
                "Must be an IANA America/ time zone, e.g. America/Chicago."
            )
        return value


class HeatmapRequest(_TripRequest):
    """`POST /heatmap` (ARCHITECTURE §3.5): the same body as `/assessments`, whose checkpoint
    calls the heatmap leaves room for."""


class AssessmentRequest(_TripRequest):
    """`POST /assessments` (ARCHITECTURE §3.4)."""


# --- The `/assessments` response (ARCHITECTURE §3.4): numbers at display precision, the
# same values the explanation quotes, and instants in the trip's zone.


def _instant(t: datetime, tz: tzinfo) -> str:
    return t.astimezone(tz).isoformat(timespec="seconds")


def _level(level: RiskLevel | None) -> str:
    return "UNKNOWN" if level is None else level.name


def _drivers(risk: Classification, values: dict[Driver, float | None]) -> list[dict[str, Any]]:
    levels = {
        Driver.WIND: risk.wind_level,
        Driver.RAIN: risk.rain_level,
        Driver.SNOW: risk.snow_level,
    }
    return [
        {
            "variable": str(driver),
            "value": values[driver],
            "unit": UNITS[driver],
            "level": _level(levels[driver]),
            # Only wind has load rules; this says the load set this variable's level.
            "load_rule": driver is Driver.WIND and risk.wind_load_escalated,
        }
        for driver in risk.drivers
    ]


def _checkpoints(route: RouteAssessment, load_lb: int, tz: tzinfo) -> list[dict[str, Any]]:
    out = []
    for c, slot, risk in zip(route.checkpoints, route.weather, route.risks, strict=True):
        shown = NO_WEATHER if slot is None else shown_weather(slot, risk, load_lb)
        hour = floor_hour_utc(c.eta)
        out.append(
            {
                "index": c.index,
                "mile": round_mi(c.mile),
                "attributed_mi": shown_mi(c.attributed_mi),
                "lat": round(c.lat, COORD_DECIMALS),
                "lon": round(c.lon, COORD_DECIMALS),
                "eta": _instant(c.eta, tz),
                "level": _level(risk.level),
                "forecast_hour": {
                    "start": _instant(hour, tz),
                    "end": _instant(hour + timedelta(seconds=SECONDS_PER_HOUR), tz),
                },
                "weather": {
                    "wind_mph": shown.wind_mph,
                    "gust_mph": shown.gust_mph,
                    "rain_in_hr": shown.rain_in_hr,
                    "snow_in_hr": shown.snow_in_hr,
                },
                "levels": {
                    "wind": _level(risk.wind_level),
                    "rain": _level(risk.rain_level),
                    "snow": _level(risk.snow_level),
                },
                "drivers": _drivers(
                    risk,
                    {
                        Driver.WIND: shown.wind_mph,
                        Driver.RAIN: shown.rain_in_hr,
                        Driver.SNOW: shown.snow_in_hr,
                    },
                ),
                "driver_text": driver_text(risk, shown, load_lb),
                "unknown_reason": risk.unknown_reason and str(risk.unknown_reason),
            }
        )
    return out


def _summary(
    route: RouteAssessment, departure: datetime, badges: list[str], tz: tzinfo
) -> dict[str, Any]:
    s = route.summary
    worst = s.worst
    return {
        "length_mi": round_mi(s.length_mi),
        "duration_s": round(s.duration_s),
        "departure_at": _instant(departure, tz),
        "arrival_at": _instant(route.checkpoints[-1].eta, tz),  # the destination's ETA (FR-07)
        "miles_by_level": {
            **{level.name: shown_mi(s.miles_by_level[level]) for level in reversed(RiskLevel)},
            "UNKNOWN": shown_mi(s.unknown_mi),
        },
        "avg_risk": s.avg_risk,
        # The complement of the UNKNOWN percentage the explanation quotes, so they agree.
        "coverage": round((100 - s.unknown_pct) / 100, PERCENT_DECIMALS + 2),
        "worst": worst
        and {
            "level": worst[0].name,
            "mile": round_mi(worst[1].mile),
            "at": _instant(worst[1].eta, tz),
        },
        "no_travel_stretches": [
            {
                "start_mi": round_mi(stretch.start_mi),
                "end_mi": round_mi(stretch.end_mi),
                "first_eta": _instant(stretch.first_eta, tz),
                "last_eta": _instant(stretch.last_eta, tz),
                "causes": [str(cause) for cause in stretch.causes],
                "load_rule": stretch.load_escalated,
            }
            for stretch in s.no_travel_stretches
        ],
        "badges": badges,
    }


def _badges(assessment: Assessment) -> list[list[str]]:
    recommendation = assessment.recommendation
    badges: list[list[str]] = [[] for _ in assessment.routes]
    if recommendation.state is not State.WITHHELD:
        badges[recommendation.order[0]].append(recommendation.state.name)
    for route, route_badges in zip(assessment.routes, badges, strict=True):
        # The same shown miles that rank the route (FR-15): any No Travel mile counts.
        if shown_mi(route.summary.miles_by_level[RiskLevel.NO_TRAVEL]) > 0:
            route_badges.append("NO_TRAVEL")
    return badges


def assessment_body(assessment: Assessment, request: dict[str, Any], tz: tzinfo) -> dict[str, Any]:
    """The `/assessments` body for a validated `AssessmentRequest` and its result."""
    departure = request["departure_at"]
    recommendation = assessment.recommendation
    ids = [route.id for route in assessment.routes]
    routes = assessment.routes
    unknown = [r for route in routes for r in route.risks if r.level is None]
    explanation = assessment.explanation
    return {
        "basis": {
            "interval_mi": request["interval_mi"],
            "load_lb": request["load_lb"],
            "departure_at": _instant(departure, tz),
            "timezone": request["timezone"],
            "scenario": request["scenario"],
        },
        "routes": [
            {
                "id": route.id,
                "summary": _summary(route, departure, badges, tz),
                "checkpoints": _checkpoints(route, request["load_lb"], tz),
            }
            for route, badges in zip(routes, _badges(assessment), strict=True)
        ],
        "recommendation": {
            "state": recommendation.state.name,
            # Withheld: no route is recommended; the ranking is by travel time only.
            "route_id": None
            if recommendation.state is State.WITHHELD
            else ids[recommendation.order[0]],
            "ranking": [ids[i] for i in recommendation.order],
            "low_confidence": recommendation.low_confidence,
            "deciding": [
                {"winner": ids[recommendation.order[0]], "other": ids[other], "key": str(key)}
                for other, key in zip(
                    recommendation.order[1:], recommendation.deciding, strict=True
                )
            ],
        },
        "explanation": {
            "headline": explanation.headline,
            "reasons": list(explanation.reasons),
            "basis": explanation.basis,
        },
        "partial_data": {
            "unknown_checkpoints": len(unknown),
            "unknown_mi": shown_mi(sum(route.summary.unknown_mi for route in routes)),
        },
        "attribution": WEATHER_ATTRIBUTION,
    }


# --- The `/heatmap` response (ARCHITECTURE §3.5): typed arrays as little-endian base64.


def _packed(array: npt.NDArray[Any], dtype: str) -> str:
    # tobytes() writes the array's logical [layer][hour][node] order whatever its strides.
    return base64.b64encode(array.astype(dtype).tobytes()).decode("ascii")


def _ring(ring: shapely.LinearRing) -> list[list[float]]:
    return [[round(lon, COORD_DECIMALS), round(lat, COORD_DECIMALS)] for lon, lat in ring.coords]


def heatmap_body(heatmap: Heatmap, tz: tzinfo) -> dict[str, Any]:
    """The `/heatmap` body; `slot_start`s in the trip's zone."""
    return {
        "lattice": {
            "lat0": LATTICE_ORIGIN_LAT,
            "lon0": LATTICE_ORIGIN_LON,
            "step_deg": heatmap.step_deg,
            "i_min": heatmap.i_min,
            "j_min": heatmap.j_min,
            "rows": heatmap.rows,
            "cols": heatmap.cols,
        },
        "nodes": _packed(heatmap.nodes, "<u2"),
        "hours": [
            {"offset_h": offset, "slot_start": _instant(start, tz)}
            for offset, start in enumerate(heatmap.slot_starts)
        ],
        "levels": _packed(heatmap.levels, "u1"),
        "values": _packed(heatmap.values, "<i2"),
        "corridor": {
            "type": "MultiPolygon",
            "coordinates": [
                [_ring(polygon.exterior), *map(_ring, polygon.interiors)]
                for polygon in heatmap.corridor.geoms
            ],
        },
        "coverage": {
            "nodes": len(heatmap.nodes),
            "unknown_nodes": heatmap.unknown_nodes,
            "partial": heatmap.partial,
            "retry_after_s": heatmap.retry_after_s,
        },
        "attribution": WEATHER_ATTRIBUTION,
    }
