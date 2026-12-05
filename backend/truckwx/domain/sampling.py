"""Checkpoints along a route: mile marks, positions, ETAs and mile attribution (FR-08, A-14)."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import pairwise

from truckwx.domain.eta import TimeProfile, eta_at, require_aware, seconds_at_mile
from truckwx.domain.geometry import (
    LonLat,
    cumulative_miles,
    point_at_mile,
    scale_to_length,
)
from truckwx.domain.thresholds import DESTINATION_MIN_GAP_MI, DURATION_TOLERANCE_S


def mile_marks(length_mi: float, interval_mi: float) -> list[float]:
    """`0, N, 2N, … ≤ L`, ending at the destination `L`.

    `L` is added when it lies more than DESTINATION_MIN_GAP_MI past the last mark; a closer
    destination replaces that mark, so there is never a near-duplicate checkpoint and the
    last mark is always `L`.
    """
    if not (
        length_mi > 0
        and interval_mi > 0
        and math.isfinite(length_mi)
        and math.isfinite(interval_mi)
    ):
        raise ValueError("route length and interval must be positive")
    marks = [k * interval_mi for k in range(math.floor(length_mi / interval_mi) + 1)]
    if len(marks) == 1 or length_mi - marks[-1] > DESTINATION_MIN_GAP_MI:
        marks.append(length_mi)
    else:
        marks[-1] = length_mi
    return marks


def stretch_bounds(marks: Sequence[float]) -> list[float]:
    """Checkpoint `i` owns the road stretch `[b[i], b[i+1])`: the miles nearest to it.

    The map colours route stretches with these same boundaries.
    """
    return [marks[0], *((a + b) / 2 for a, b in pairwise(marks)), marks[-1]]


def attributed_miles(marks: Sequence[float]) -> list[float]:
    """Miles each checkpoint represents (A-14): `(m[i+1] - m[i-1]) / 2`, half gaps at the ends.

    The values telescope to the route length.
    """
    return [end - start for start, end in pairwise(stretch_bounds(marks))]


@dataclass(frozen=True, slots=True)
class Checkpoint:
    """One checkpoint; `eta` is a UTC datetime (the API converts it to the trip zone)."""

    index: int
    mile: float
    lon: float
    lat: float
    eta: datetime
    attributed_mi: float
    stretch_start_mi: float
    stretch_end_mi: float


@dataclass(frozen=True, slots=True)
class SampledRoute:
    checkpoints: tuple[Checkpoint, ...]
    # Provider length / polyline length, and whether it is outside the FR-08 tolerance.
    length_scale: float
    length_scale_out_of_range: bool


def sample_route(
    coords: Sequence[LonLat],
    cum_s: Sequence[float],
    length_mi: float,
    duration_s: float,
    interval_mi: float,
    departure: datetime,
) -> SampledRoute:
    """Checkpoints every `interval_mi` along the road, with positions, ETAs and attribution.

    `cum_s[i]` is the provider's travel time in seconds from the origin to `coords[i]`: it
    starts at 0 and ends within DURATION_TOLERANCE_S of the provider's `duration_s`, so the
    destination's ETA is the arrival. A route set sent back by the browser is checked here.
    """
    require_aware(departure)
    if not (cum_s and abs(cum_s[-1] - duration_s) <= DURATION_TOLERANCE_S):
        raise ValueError("cum_s must end at the route duration")
    scaled = scale_to_length(cumulative_miles(coords), length_mi)
    profile = TimeProfile(scaled.miles, cum_s)
    marks = mile_marks(length_mi, interval_mi)
    bounds = stretch_bounds(marks)
    checkpoints = []
    for i, (mile, attributed) in enumerate(zip(marks, attributed_miles(marks), strict=True)):
        lon, lat = point_at_mile(coords, scaled.miles, mile)
        eta = eta_at(departure, seconds_at_mile(profile, mile))
        checkpoints.append(
            Checkpoint(i, mile, lon, lat, eta, attributed, bounds[i], bounds[i + 1])
        )
    return SampledRoute(tuple(checkpoints), scaled.k, scaled.k_out_of_range)
