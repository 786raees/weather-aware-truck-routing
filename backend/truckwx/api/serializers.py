from typing import Any, Final

from rest_framework import serializers

from truckwx.api.errors import SamePlace
from truckwx.clients.geoapify import EAST, NORTH, SOUTH, WEST
from truckwx.domain.geometry import haversine_mi

SAME_PLACE_MI: Final = 1.0  # closer than this, there is nothing to route (FR-01)
OUTSIDE_LOWER_48: Final = "Must be in the contiguous United States."


class PlacesQuery(serializers.Serializer):
    # Counted after trimming; FR-01 starts suggesting at 3 characters.
    q = serializers.CharField(min_length=3, max_length=100)


def _coordinate(low: float, high: float) -> serializers.FloatField:
    messages = {"min_value": OUTSIDE_LOWER_48, "max_value": OUTSIDE_LOWER_48}
    return serializers.FloatField(min_value=low, max_value=high, error_messages=messages)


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
