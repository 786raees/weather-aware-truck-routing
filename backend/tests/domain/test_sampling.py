import math
import time
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests.domain.routes import straight_route
from truckwx.domain.sampling import attributed_miles, mile_marks, sample_route, stretch_bounds
from truckwx.domain.thresholds import CHECKPOINT_INTERVALS_MI, DEFAULT_INTERVAL_MI

DEPARTURE = datetime(2026, 12, 7, 14, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("interval_mi", "count"), list(zip(CHECKPOINT_INTERVALS_MI, (63, 26, 14), strict=True))
)
def test_612_mile_route_checkpoints(interval_mi: int, count: int) -> None:
    coords, cum_s = straight_route(612.0, vertices=200)
    route = sample_route(coords, cum_s, 612.0, cum_s[-1], interval_mi, DEPARTURE)
    # 0, N, 2N, ... up to 600 (or 610), then the destination at 612.
    expected = [*range(0, 612, interval_mi), 612]
    assert [c.mile for c in route.checkpoints] == pytest.approx(expected)
    assert len(route.checkpoints) == count
    assert [c.index for c in route.checkpoints] == list(range(len(expected)))


@pytest.mark.parametrize(
    ("length_mi", "expected"),
    [
        (600.0, [*range(0, 601, DEFAULT_INTERVAL_MI)]),
        # Within 0.01 mi of the last mark: the destination replaces it, no near-duplicate.
        (600.005, [*range(0, 576, DEFAULT_INTERVAL_MI), 600.005]),
        (600.011, [*range(0, 601, DEFAULT_INTERVAL_MI), 600.011]),
        (8.0, [0, 8.0]),
        (25.0, [0, 25.0]),
    ],
)
def test_mile_marks_end_exactly_at_the_destination(
    length_mi: float, expected: list[float]
) -> None:
    marks = mile_marks(length_mi, DEFAULT_INTERVAL_MI)
    assert marks == expected
    assert len(marks) == len(set(marks))


@pytest.mark.parametrize(
    ("length_mi", "interval_mi"),
    [
        (0, DEFAULT_INTERVAL_MI),
        (-1, DEFAULT_INTERVAL_MI),
        (100, 0),
        (math.nan, DEFAULT_INTERVAL_MI),
        (100, math.inf),
    ],
)
def test_mile_marks_reject_non_positive_input(length_mi: float, interval_mi: float) -> None:
    with pytest.raises(ValueError, match="positive"):
        mile_marks(length_mi, interval_mi)


def test_attribution_is_half_the_gap_on_each_side() -> None:
    marks = [0.0, 25.0, 50.0, 62.0]
    assert stretch_bounds(marks) == [0.0, 12.5, 37.5, 56.0, 62.0]
    # (m[i+1] - m[i-1]) / 2, with half gaps at both ends.
    assert attributed_miles(marks) == [12.5, 25.0, 18.5, 6.0]


@settings(deadline=None)  # wall-clock deadlines flake on loaded CI runners
@given(
    length_mi=st.floats(min_value=1, max_value=3500, allow_nan=False),
    interval_mi=st.sampled_from(CHECKPOINT_INTERVALS_MI),
)
def test_attribution_sums_to_the_route_length(length_mi: float, interval_mi: int) -> None:
    marks = mile_marks(length_mi, interval_mi)
    assert marks[0] == 0
    assert marks[-1] == length_mi
    assert all(a < b for a, b in pairwise(marks))
    assert abs(sum(attributed_miles(marks)) - length_mi) <= 1e-9


def test_checkpoints_carry_position_attribution_and_stretch() -> None:
    coords, cum_s = straight_route(612.0, vertices=200)
    route = sample_route(coords, cum_s, 612.0, cum_s[-1], DEFAULT_INTERVAL_MI, DEPARTURE)
    first, second, last = route.checkpoints[0], route.checkpoints[1], route.checkpoints[-1]
    assert (first.lon, first.lat) == pytest.approx(coords[0])
    assert (last.lon, last.lat) == pytest.approx(coords[-1])
    assert (second.attributed_mi, second.stretch_start_mi, second.stretch_end_mi) == (
        25.0,
        12.5,
        37.5,
    )
    assert (last.attributed_mi, last.stretch_start_mi, last.stretch_end_mi) == (6.0, 606.0, 612.0)
    assert route.length_scale == pytest.approx(1.0)
    assert route.length_scale_out_of_range is False


def test_provider_length_one_percent_longer_scales_the_mile_markers() -> None:
    coords, cum_s = straight_route(600.0, vertices=300)
    route = sample_route(coords, cum_s, 606.0, cum_s[-1], DEFAULT_INTERVAL_MI, DEPARTURE)
    assert route.checkpoints[-1].mile == 606.0
    assert route.length_scale == pytest.approx(1.01)
    # Logged by the caller and still served.
    assert route.length_scale_out_of_range is True
    # Positions follow the scaled markers: mile 303 is the geometric midpoint.
    mid = next(c for c in route.checkpoints if c.mile == 300.0)
    expected_lat = coords[0][1] + (coords[-1][1] - coords[0][1]) * 300 / 606
    assert mid.lat == pytest.approx(expected_lat, abs=1e-6)


@pytest.mark.perf
def test_sampling_three_long_routes_is_fast() -> None:
    routes = [straight_route(1500.0, vertices=10_000, lon=-100.0 + i) for i in range(3)]
    departure = DEPARTURE + timedelta(hours=1)
    # Best of 10 runs: machine load only ever slows a run, while a regression slows every
    # run. Measured on the dev machine: 30-47 ms idle (the STORY-04 50 ms target) and at
    # most 70 ms while a full mutation run loaded it. The bound leaves 3.5x headroom over
    # the loaded time, so a busy machine does not fail it; it catches slowdowns of about
    # 5x or more, not small ones.
    runs = []
    for _ in range(10):
        started = time.perf_counter()
        for coords, cum_s in routes:
            sample_route(coords, cum_s, 1500.0, cum_s[-1], CHECKPOINT_INTERVALS_MI[0], departure)
        runs.append(time.perf_counter() - started)
    assert min(runs) < 0.250


@pytest.mark.parametrize("offset_s", [-1.0, 0.0, 1.0])
def test_duration_within_a_second_of_cum_s_is_accepted(offset_s: float) -> None:
    coords, cum_s = straight_route(100.0, vertices=5)
    route = sample_route(
        coords, cum_s, 100.0, cum_s[-1] + offset_s, DEFAULT_INTERVAL_MI, DEPARTURE
    )
    assert route.checkpoints[-1].eta == DEPARTURE + timedelta(seconds=cum_s[-1])


@pytest.mark.parametrize("offset_s", [-1.01, 1.01, math.nan])
def test_duration_that_disagrees_with_cum_s_is_rejected(offset_s: float) -> None:
    coords, cum_s = straight_route(100.0, vertices=5)
    with pytest.raises(ValueError, match="route duration"):
        sample_route(coords, cum_s, 100.0, cum_s[-1] + offset_s, DEFAULT_INTERVAL_MI, DEPARTURE)


def test_empty_cum_s_is_rejected() -> None:
    with pytest.raises(ValueError, match="route duration"):
        sample_route([], [], 100.0, 0.0, DEFAULT_INTERVAL_MI, DEPARTURE)
