"""Route geometry measured along the road (FR-08): miles, length scaling, positions, RDP.

Coordinates are `(lon, lat)` in degrees, the GeoJSON order the routing provider and the map
use.
"""

import math
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import accumulate
from typing import Final

from truckwx.domain.thresholds import LENGTH_SCALE_TOLERANCE
from truckwx.domain.units import METERS_PER_MILE

EARTH_RADIUS_MI: Final = 6_371_008.8 / METERS_PER_MILE  # IUGG mean Earth radius

LonLat = tuple[float, float]


def haversine_mi(a: LonLat, b: LonLat) -> float:
    """Great-circle distance in miles between two `(lon, lat)` points."""
    return cumulative_miles([a, b])[1]


def cumulative_miles(coords: Sequence[LonLat]) -> list[float]:
    """Haversine miles from the first vertex to each vertex, along the polyline."""
    if len(coords) < 2:
        raise ValueError("a route needs at least two vertices")
    # The haversine formula inlined over precomputed radians and cosines, with the per-vertex
    # work in C builtins (map, zip, accumulate): this runs for every vertex of every route on
    # each assessment (10k+ vertices per long route).
    lons, lats = zip(*coords, strict=True)
    if not all(map(math.isfinite, lons + lats)):
        raise ValueError("non-finite coordinates")
    lam = list(map(math.radians, lons))
    phi = list(map(math.radians, lats))
    cos_phi = list(map(math.cos, phi))
    sin, asin, sqrt, diameter = math.sin, math.asin, math.sqrt, 2 * EARTH_RADIUS_MI
    steps = [
        diameter * asin(sqrt(sin((p2 - p1) / 2) ** 2 + c1 * c2 * sin((l2 - l1) / 2) ** 2))
        for p1, p2, c1, c2, l1, l2 in zip(
            phi, phi[1:], cos_phi, cos_phi[1:], lam, lam[1:], strict=False
        )
    ]
    return list(accumulate(steps, initial=0.0))


@dataclass(frozen=True, slots=True)
class ScaledMiles:
    """Vertex miles scaled so the polyline's length is the provider's `length_mi`."""

    miles: tuple[float, ...]
    # length_mi / geometric length.
    k: float
    # k is outside 1 ± LENGTH_SCALE_TOLERANCE: the caller logs it (no I/O here) and still serves.
    k_out_of_range: bool


def scale_to_length(cumulative: Sequence[float], length_mi: float) -> ScaledMiles:
    """Scale cumulative miles by `k = length_mi / geometric length`, ending at `length_mi`."""
    geometric = cumulative[-1] if cumulative else 0.0
    if not (geometric > 0 and length_mi > 0 and math.isfinite(geometric + length_mi)):
        raise ValueError("route and provider lengths must be positive and finite")
    k = length_mi / geometric
    # Pin the end exactly (and clamp rounding above it) so the destination's mile marker is
    # the distance the provider reports and the UI shows.
    miles = [min(m * k, length_mi) for m in cumulative]
    miles[-1] = length_mi
    # The epsilon absorbs float rounding in k, so both bounds (0.995 and 1.005) are in range.
    return ScaledMiles(tuple(miles), k, abs(k - 1) > LENGTH_SCALE_TOLERANCE + 1e-12)


def locate(xs: Sequence[float], x: float) -> tuple[int, float]:
    """Segment `i` and fraction `f` with `x = xs[i] + f·(xs[i+1] - xs[i])`.

    `xs` is non-decreasing with at least two values; `x` must lie within it.
    """
    if len(xs) < 2:
        raise ValueError("need at least two values to interpolate between")
    if not xs[0] <= x <= xs[-1]:
        raise ValueError(f"{x} is outside [{xs[0]}, {xs[-1]}]")
    # bisect_right skips repeated values, so xs[i + 1] > x >= xs[i] and never divides by 0.
    i = bisect_right(xs, x) - 1
    if i == len(xs) - 1:
        return i - 1, 1.0
    return i, (x - xs[i]) / (xs[i + 1] - xs[i])


def point_at_mile(coords: Sequence[LonLat], miles: Sequence[float], mile: float) -> LonLat:
    """Position at `mile` along the road, interpolated between the two enclosing vertices."""
    if len(coords) != len(miles):
        raise ValueError("coords and miles must be parallel")
    i, f = locate(miles, mile)
    (lon0, lat0), (lon1, lat1) = coords[i], coords[i + 1]
    return lon0 + f * (lon1 - lon0), lat0 + f * (lat1 - lat0)


def simplify(
    coords: Sequence[LonLat], cum_s: Sequence[float], tolerance_mi: float
) -> tuple[list[LonLat], list[float]]:
    """Ramer-Douglas-Peucker: drop vertices within `tolerance_mi` of the simplified line.

    Each kept vertex keeps its `cum_s`, so the time profile survives simplification.
    """
    if len(coords) != len(cum_s) or len(coords) < 2:
        raise ValueError("coords and cum_s must be parallel, with at least two vertices")
    # A negative tolerance never ends the split loop; NaN or inf would drop vertices silently.
    if not (math.isfinite(tolerance_mi) and tolerance_mi >= 0):
        raise ValueError("tolerance must be a finite, non-negative distance")
    # Miles east and north of (0, 0) before the cos(lat) of each segment's start is applied.
    # The distance maths is inlined in the loop below: it runs for every vertex of every
    # route on each /routes call (NFR-P3), and function calls per vertex tripled its cost.
    xs = [EARTH_RADIUS_MI * math.radians(lon) for lon, _ in coords]
    ys = [EARTH_RADIUS_MI * math.radians(lat) for _, lat in coords]
    tolerance_sq = tolerance_mi * tolerance_mi
    keep = [False] * len(coords)
    keep[0] = keep[-1] = True
    # An explicit stack instead of recursion: a 10k-vertex route can nest deeply.
    stack = [(0, len(coords) - 1)]
    while stack:
        start, end = stack.pop()
        # shortcut: equirectangular miles with the segment start's cos(lat), so the error
        # grows with the latitude span of a kept segment (small at the 30 m tolerance, where
        # kept segments are short); use a projected CRS if long segments must be exact.
        cos_lat = math.cos(math.radians(coords[start][1]))
        x0, y0 = xs[start], ys[start]
        bx, by = (xs[end] - x0) * cos_lat, ys[end] - y0
        length_sq = bx * bx + by * by
        farthest, distance_sq = start, 0.0
        for i in range(start + 1, end):
            px, py = (xs[i] - x0) * cos_lat, ys[i] - y0
            # Distance to the segment, not the infinite line: the projection is clamped to its
            # ends (branches, not min/max calls: this line runs for every vertex).
            dot = px * bx + py * by
            if dot <= 0:  # behind the start, or a zero-length segment
                dx, dy = px, py
            elif dot >= length_sq:  # past the end
                dx, dy = px - bx, py - by
            else:
                t = dot / length_sq
                dx, dy = px - t * bx, py - t * by
            d_sq = dx * dx + dy * dy
            if d_sq > distance_sq:
                farthest, distance_sq = i, d_sq
        if distance_sq > tolerance_sq:
            keep[farthest] = True
            stack += [(start, farthest), (farthest, end)]
    kept = [i for i, k in enumerate(keep) if k]
    return [coords[i] for i in kept], [cum_s[i] for i in kept]
