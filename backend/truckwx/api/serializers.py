import itertools
import math
from typing import Any, Final

from rest_framework import serializers

from truckwx.api.errors import SamePlace
from truckwx.clients.geoapify import EAST, NORTH, SOUTH, WEST
from truckwx.domain.geometry import haversine_mi
from truckwx.domain.thresholds import DURATION_TOLERANCE_S

SAME_PLACE_MI: Final = 1.0  # closer than this, there is nothing to route (FR-01)
ROUTE_IDS: Final = ("A", "B", "C")
MAX_VERTICES: Final = 10_000
MAX_ROADS: Final = 2
OUTSIDE_LOWER_48: Final = "Must be in the contiguous United States."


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
