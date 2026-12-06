import math
import random

import pytest

from truckwx.domain.lattice import nearest_node, node_position
from truckwx.domain.thresholds import HEATMAP_LATTICE_DEG

# Lower-48 bounding box (A-08).
SOUTH, NORTH, WEST, EAST = 24.40, 49.39, -124.85, -66.88


def test_origin_is_node_zero() -> None:
    assert nearest_node(24.0, -125.0) == (0, 0)
    assert node_position(0, 0) == (24.0, -125.0)


def test_node_position_steps_half_a_degree() -> None:
    assert node_position(2, 3) == (25.0, -123.5)


def test_a_coarser_lattice_keeps_every_other_node() -> None:
    assert node_position(3, 5, 1.0) == node_position(6, 10) == (27.0, -120.0)
    assert nearest_node(27.4, -120.4, 1.0) == (3, 5)
    assert nearest_node(27.5, -119.5, 1.0) == (4, 6)  # halfway still goes north and east


def test_a_point_halfway_between_nodes_goes_north_and_east() -> None:
    assert nearest_node(24.25, -124.75) == (1, 1)


def test_random_lower_48_points_round_trip() -> None:
    rng = random.Random(20261207)
    for _ in range(1000):
        lat, lon = rng.uniform(SOUTH, NORTH), rng.uniform(WEST, EAST)
        i, j = nearest_node(lat, lon)
        node_lat, node_lon = node_position(i, j)
        assert abs(node_lat - lat) <= HEATMAP_LATTICE_DEG / 2 + 1e-9
        assert abs(node_lon - lon) <= HEATMAP_LATTICE_DEG / 2 + 1e-9
        assert nearest_node(node_lat, node_lon) == (i, j)


@pytest.mark.parametrize(("i", "j"), [(0, 0), (1, 233), (51, 0), (51, 116)])
def test_node_round_trips_through_its_position(i: int, j: int) -> None:
    assert nearest_node(*node_position(i, j)) == (i, j)


@pytest.mark.parametrize(
    ("lat", "lon"), [(math.nan, -100.0), (40.0, math.inf), (-math.inf, math.nan)]
)
def test_nearest_node_rejects_non_finite_coordinates(lat: float, lon: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        nearest_node(lat, lon)
