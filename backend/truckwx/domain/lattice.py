"""Global heatmap lattice (ADR-07): node `(i, j)` sits at `(lat0 + i·Δ, lon0 + j·Δ)`.

Every search uses the same nodes, so weather cache keys are shared across searches.
"""

import math

from truckwx.domain.thresholds import HEATMAP_LATTICE_DEG, LATTICE_ORIGIN_LAT, LATTICE_ORIGIN_LON


def node_position(i: int, j: int) -> tuple[float, float]:
    """`(lat, lon)` of lattice node `(i, j)`."""
    return (
        LATTICE_ORIGIN_LAT + i * HEATMAP_LATTICE_DEG,
        LATTICE_ORIGIN_LON + j * HEATMAP_LATTICE_DEG,
    )


def nearest_node(lat: float, lon: float) -> tuple[int, int]:
    """Node `(i, j)` nearest to `(lat, lon)`; a point halfway between nodes goes north/east."""
    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise ValueError(f"lattice position needs finite coordinates, got ({lat}, {lon})")
    # floor(x + 0.5) instead of round(): round() sends exact halves to the even node.
    return (
        math.floor((lat - LATTICE_ORIGIN_LAT) / HEATMAP_LATTICE_DEG + 0.5),
        math.floor((lon - LATTICE_ORIGIN_LON) / HEATMAP_LATTICE_DEG + 0.5),
    )
