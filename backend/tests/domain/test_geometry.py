import math

import pytest

from tests.domain.routes import MILES_PER_DEGREE_LAT, straight_route
from truckwx.domain.geometry import (
    cumulative_miles,
    haversine_mi,
    locate,
    point_at_mile,
    scale_to_length,
    simplify,
)


def test_haversine_one_degree_of_latitude() -> None:
    assert haversine_mi((-100.0, 30.0), (-100.0, 31.0)) == pytest.approx(69.09, abs=0.01)
    assert haversine_mi((-100.0, 30.0), (-100.0, 30.0)) == 0


def test_haversine_dallas_to_denver() -> None:
    # Great-circle distance between the two city centres is about 663 mi.
    assert haversine_mi((-96.797, 32.777), (-104.990, 39.739)) == pytest.approx(663, abs=2)


def test_cumulative_miles_runs_along_the_polyline() -> None:
    coords, _ = straight_route(100.0, vertices=11)
    miles = cumulative_miles(coords)
    assert miles[0] == 0
    assert miles == pytest.approx([10.0 * i for i in range(11)])


@pytest.mark.parametrize(
    "bad", [(-100.0, math.nan), (math.inf, 30.0), (-100.0, -math.inf)], ids=["nan", "inf", "-inf"]
)
def test_cumulative_miles_rejects_non_finite_coordinates(bad: tuple[float, float]) -> None:
    with pytest.raises(ValueError, match="non-finite coordinates"):
        cumulative_miles([(-100.0, 30.0), bad, (-100.0, 31.0)])


def test_cumulative_miles_needs_two_vertices() -> None:
    with pytest.raises(ValueError, match="two vertices"):
        cumulative_miles([(-100.0, 30.0)])


@pytest.mark.parametrize(
    ("provider_share", "flagged"),
    [
        (1.01, True),
        (1.0051, True),
        (1.005, False),  # the bounds themselves are within tolerance
        (1.004, False),
        (0.996, False),
        (0.995, False),
        (0.9949, True),
        (0.994, True),
    ],
)
def test_scale_to_length_pins_the_end_and_flags_large_k(
    provider_share: float, flagged: bool
) -> None:
    geometric = [0.0, 100.0, 250.0, 400.0]
    scaled = scale_to_length(geometric, 400.0 * provider_share)
    assert scaled.miles[-1] == 400.0 * provider_share
    assert scaled.k == pytest.approx(provider_share)
    assert scaled.miles[1] == pytest.approx(100.0 * provider_share)
    assert scaled.k_out_of_range is flagged


def test_scale_to_length_pins_the_end_when_k_is_flagged() -> None:
    # 1.1 * (1.3 / 1.1) rounds to 1.2999999999999998 without the pin.
    scaled = scale_to_length([0.0, 1.1], 1.3)
    assert scaled.miles[-1] == 1.3
    assert scaled.k_out_of_range is True


def test_scale_to_length_keeps_a_repeated_last_vertex_at_the_end() -> None:
    scaled = scale_to_length([0.0, 0.1, 0.3, 0.3], 0.33)
    assert scaled.miles[-2:] == (0.33, 0.33)


@pytest.mark.parametrize(
    ("cumulative", "length_mi"),
    [
        ([], 10.0),
        ([0.0, 0.0], 10.0),
        ([0.0, 10.0], 0.0),
        ([0.0, 10.0], -5.0),
        ([0.0, 10.0], math.inf),
        ([0.0, math.inf], 10.0),
        ([0.0, math.nan], 10.0),
    ],
)
def test_scale_to_length_rejects_degenerate_lengths(
    cumulative: list[float], length_mi: float
) -> None:
    with pytest.raises(ValueError, match="positive"):
        scale_to_length(cumulative, length_mi)


def test_locate_finds_segment_and_fraction() -> None:
    xs = [0.0, 10.0, 10.0, 30.0]
    assert locate(xs, 0.0) == (0, 0.0)
    assert locate(xs, 5.0) == (0, 0.5)
    # A repeated value (zero-length segment) is skipped, never divided by.
    assert locate(xs, 10.0) == (2, 0.0)
    assert locate(xs, 25.0) == (2, 0.75)
    assert locate(xs, 30.0) == (2, 1.0)


@pytest.mark.parametrize("x", [-0.001, 30.001, math.nan])
def test_locate_rejects_values_outside_the_range(x: float) -> None:
    with pytest.raises(ValueError, match="outside"):
        locate([0.0, 10.0, 30.0], x)


@pytest.mark.parametrize("xs", [[], [0.0]])
def test_locate_needs_two_values(xs: list[float]) -> None:
    with pytest.raises(ValueError, match="two values"):
        locate(xs, 0.0)


def test_point_at_mile_rejects_mismatched_input() -> None:
    with pytest.raises(ValueError, match="parallel"):
        point_at_mile([(-100.0, 30.0), (-100.0, 31.0)], [0.0, 30.0, 69.0], 10.0)


def test_point_at_mile_follows_the_road_around_a_corner() -> None:
    # North one degree along the meridian, then east one degree along the parallel.
    coords = [(-100.0, 30.0), (-100.0, 31.0), (-99.0, 31.0)]
    miles = cumulative_miles(coords)
    north_leg = MILES_PER_DEGREE_LAT
    east_leg = miles[2] - miles[1]

    lon, lat = point_at_mile(coords, miles, north_leg / 2)
    assert (lon, lat) == pytest.approx((-100.0, 30.5), abs=1e-6)

    lon, lat = point_at_mile(coords, miles, north_leg + east_leg / 2)
    assert (lon, lat) == pytest.approx((-99.5, 31.0), abs=1e-6)
    # Road distance, not a straight line: the point is much closer than its mile marker.
    assert haversine_mi(coords[0], (lon, lat)) < north_leg + east_leg / 2 - 15

    assert point_at_mile(coords, miles, miles[-1]) == pytest.approx(coords[-1], abs=1e-6)


def test_point_at_mile_off_the_midpoints_of_unequal_legs() -> None:
    # North one degree (about 69.1 mi), then east two degrees along 31°N (about 118.5 mi).
    coords = [(-100.0, 30.0), (-100.0, 31.0), (-98.0, 31.0)]
    miles = cumulative_miles(coords)
    north_leg, east_leg = miles[1], miles[2] - miles[1]
    # The great circle cuts slightly inside the parallel, hence the 0.01 mi tolerance.
    assert east_leg == pytest.approx(
        2 * MILES_PER_DEGREE_LAT * math.cos(math.radians(31)), abs=0.01
    )

    # 30% of the way up the north leg.
    assert point_at_mile(coords, miles, 0.3 * north_leg) == pytest.approx((-100.0, 30.3), abs=1e-6)
    # A quarter of the way along the east leg: half a degree east of the corner.
    assert point_at_mile(coords, miles, north_leg + east_leg / 4) == pytest.approx(
        (-99.5, 31.0), abs=1e-6
    )


def test_simplify_drops_collinear_vertices_and_keeps_corners_with_their_times() -> None:
    coords = [(-100.0, 30.0), (-100.0, 30.5), (-100.0, 31.0), (-99.5, 31.0), (-99.0, 31.0)]
    cum_s = [0.0, 100.0, 200.0, 300.0, 400.0]
    kept, kept_s = simplify(coords, cum_s, tolerance_mi=0.0186)
    assert kept == [(-100.0, 30.0), (-100.0, 31.0), (-99.0, 31.0)]
    assert kept_s == [0.0, 200.0, 400.0]


def test_simplify_drops_wiggles_inside_the_tolerance_only() -> None:
    # A 0.0001° (about 7 m) wiggle is dropped at 30 m, a 0.01° (about 0.7 mi) one is kept.
    coords = [(-100.0, 30.0), (-99.9999, 30.5), (-100.0, 31.0), (-99.99, 31.5), (-100.0, 32.0)]
    kept, kept_s = simplify(coords, [0.0, 1.0, 2.0, 3.0, 4.0], tolerance_mi=0.0186)
    assert kept == [(-100.0, 30.0), (-100.0, 31.0), (-99.99, 31.5), (-100.0, 32.0)]
    assert kept_s == [0.0, 2.0, 3.0, 4.0]


def test_simplify_handles_a_route_that_returns_to_its_start() -> None:
    coords = [(-100.0, 30.0), (-100.0, 30.0001), (-99.0, 30.0), (-100.0, 30.0)]
    kept, kept_s = simplify(coords, [0.0, 1.0, 2.0, 3.0], tolerance_mi=0.0186)
    assert kept == [(-100.0, 30.0), (-99.0, 30.0), (-100.0, 30.0)]
    assert kept_s == [0.0, 2.0, 3.0]


def test_simplify_measures_to_the_segment_not_the_infinite_line() -> None:
    # The middle vertex overshoots the end on the same meridian: 0 mi from the line through
    # the ends, but about 35 mi past the segment, so it is a real turn and is kept.
    coords = [(-100.0, 30.0), (-100.0, 31.5), (-100.0, 31.0)]
    kept, kept_s = simplify(coords, [0.0, 1.0, 2.0], tolerance_mi=0.0186)
    assert kept == coords
    assert kept_s == [0.0, 1.0, 2.0]


def test_simplify_keeps_a_two_vertex_route() -> None:
    coords = [(-100.0, 30.0), (-99.0, 30.0)]
    assert simplify(coords, [0.0, 60.0], tolerance_mi=0.0186) == (coords, [0.0, 60.0])


@pytest.mark.parametrize(
    ("coords", "cum_s"),
    [([(-100.0, 30.0), (-99.0, 30.0)], [0.0]), ([(-100.0, 30.0)], [0.0])],
)
def test_simplify_rejects_mismatched_or_short_input(
    coords: list[tuple[float, float]], cum_s: list[float]
) -> None:
    with pytest.raises(ValueError, match="parallel"):
        simplify(coords, cum_s, tolerance_mi=0.0186)


@pytest.mark.parametrize("tolerance_mi", [-1.0, math.nan, math.inf])
def test_simplify_rejects_an_invalid_tolerance(tolerance_mi: float) -> None:
    coords = [(-100.0, 30.0), (-100.0, 30.5), (-100.0, 31.0)]
    with pytest.raises(ValueError, match="tolerance"):
        simplify(coords, [0.0, 1.0, 2.0], tolerance_mi)
