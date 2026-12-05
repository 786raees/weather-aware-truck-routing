"""Synthetic routes for the route-math tests."""

import math

from truckwx.domain.geometry import EARTH_RADIUS_MI
from truckwx.domain.units import SECONDS_PER_HOUR

MILES_PER_DEGREE_LAT = EARTH_RADIUS_MI * math.pi / 180


def straight_route(
    length_mi: float, vertices: int, speed_mph: float = 60.0, lon: float = -100.0
) -> tuple[list[tuple[float, float]], list[float]]:
    """A route due north along one meridian from 30°N, with evenly spaced vertices.

    Returns `(coords, cum_s)` for a truck at constant speed.
    """
    step_mi = length_mi / (vertices - 1)
    miles = [i * step_mi for i in range(vertices)]
    coords = [(lon, 30.0 + m / MILES_PER_DEGREE_LAT) for m in miles]
    return coords, [m / speed_mph * SECONDS_PER_HOUR for m in miles]
