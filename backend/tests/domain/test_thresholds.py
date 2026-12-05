"""Pin the PRD and decision constants so a change to one is a deliberate, reviewed edit."""

from truckwx.domain import thresholds


def test_decision_constants_match_the_prd() -> None:
    assert thresholds.CHECKPOINT_INTERVALS_MI == (10, 25, 50)  # FR-04
    assert thresholds.DEFAULT_INTERVAL_MI == 25  # FR-04
    assert thresholds.CORRIDOR_HALF_WIDTH_MI == 30  # A-11
    assert thresholds.LOW_CONFIDENCE_UNKNOWN_SHARE == 0.10  # FR-13
    assert thresholds.TRUCK_GROSS_LB == 80_000  # C-3
    assert (thresholds.LOAD_MIN_LB, thresholds.LOAD_MAX_LB) == (0, 80_000)  # FR-03, A-04


def test_sampling_constants_match_fr_08() -> None:
    assert thresholds.LENGTH_SCALE_TOLERANCE == 0.005  # FR-08: within 0.5%
    assert thresholds.DESTINATION_MIN_GAP_MI == 0.01  # FR-08
    assert thresholds.DURATION_TOLERANCE_S == 1.0  # FR-07, STORY-04 AC 6


def test_lattice_constants_match_adr_07() -> None:
    assert thresholds.HEATMAP_LATTICE_DEG == 0.5
    assert (thresholds.LATTICE_ORIGIN_LAT, thresholds.LATTICE_ORIGIN_LON) == (24.0, -125.0)
