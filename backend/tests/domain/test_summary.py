import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests.domain.decision import (
    DEPARTURE,
    NT,
    H,
    L,
    M,
    S,
    U,
    checkpoints,
    eta,
    levels,
    risk,
    route,
    summary,
)
from truckwx.domain.risk import Driver, RiskLevel
from truckwx.domain.sampling import mile_marks
from truckwx.domain.summary import (
    NoTravelStretch,
    Place,
    round_half_up,
    round_mi,
    round_minutes,
    shown_mi,
    shown_pct,
    summarize,
)
from truckwx.domain.thresholds import CHECKPOINT_INTERVALS_MI, DEFAULT_INTERVAL_MI, MIN_SHOWN_MI
from truckwx.domain.units import SECONDS_PER_HOUR

WIND = (Driver.WIND,)
N = DEFAULT_INTERVAL_MI


def test_fr12_fixture_route() -> None:
    # 600 mi at 25 mi: 12.5 mi at each end, 25 mi per inner checkpoint.
    s = route(levels((L, 1), (S, 2), (H, 4), (L, 18)))
    assert s.miles_by_level == {L: 450.0, M: 0.0, H: 100.0, S: 50.0, NT: 0.0}
    assert s.unknown_mi == 0
    assert s.length_mi == 600
    # (50 * 3 + 100 * 2) / 600 = 0.5833..., kept at two places.
    assert s.avg_risk == 0.58
    assert s.worst == (S, Place(N, eta(N), WIND, False))
    assert s.first_at == {
        L: Place(0.0, DEPARTURE, WIND, False),
        S: Place(N, eta(N), WIND, False),
        H: Place(75.0, eta(75), WIND, False),
    }
    assert s.coverage == 1.0
    assert s.unknown_pct == 0
    assert s.no_travel_stretches == ()


@given(
    data=st.data(),
    length_mi=st.floats(min_value=0.1, max_value=3000),
    interval_mi=st.sampled_from(CHECKPOINT_INTERVALS_MI),
)
def test_levels_sum_to_the_route_length(
    data: st.DataObject, length_mi: float, interval_mi: int
) -> None:
    marks = mile_marks(length_mi, interval_mi)
    per_checkpoint = data.draw(
        st.lists(st.sampled_from([*RiskLevel, None]), min_size=len(marks), max_size=len(marks))
    )
    s = summarize(checkpoints(marks), [risk(x) for x in per_checkpoint], SECONDS_PER_HOUR)
    assert abs(sum(s.miles_by_level.values()) + s.unknown_mi - length_mi) <= 0.1
    # Nonzero miles never show or rank as zero, and zero never shows as more.
    for miles in s.miles_by_level.values():
        assert (shown_mi(miles) > 0) == (miles > 0)
    assert set(s.miles_by_level) == set(RiskLevel)
    assert 0 <= s.coverage <= 1
    if all(x is None for x in per_checkpoint):
        assert s.avg_risk is None
        assert s.worst is None
    else:
        assert s.avg_risk is not None
        assert 0 <= s.avg_risk <= 4
        worst = max(x for x in per_checkpoint if x is not None)
        assert s.worst is not None
        assert s.worst[0] is worst
        assert s.worst[1].mile == marks[per_checkpoint.index(worst)]


def test_avg_risk_is_none_when_every_checkpoint_is_unknown() -> None:
    s = route([U] * 5)
    assert s.avg_risk is None
    assert s.worst is None
    assert s.first_at == {}
    assert s.miles_by_level == dict.fromkeys(RiskLevel, 0.0)
    assert s.unknown_mi == 100
    assert s.coverage == 0
    assert s.unknown_pct == 100


def test_unknown_miles_stay_out_of_the_average() -> None:
    # 100 mi: Severe 25 + 12.5 at the end, UNKNOWN the rest (62.5 mi).
    s = route([U, U, U, S, S])
    assert s.miles_by_level[S] == 37.5
    assert s.unknown_mi == 62.5
    assert s.avg_risk == 3.0
    assert s.coverage == 0.375
    assert s.unknown_pct == 62.5


def test_avg_risk_weights_by_attributed_miles() -> None:
    # Ends carry half the miles of the inner checkpoints: (12.5*4 + 25*0 + 12.5*0) / 50.
    assert route([NT, L, L]).avg_risk == 1.0


def test_no_travel_stretches_use_attribution_boundaries() -> None:
    per_checkpoint = levels((L, 3), (NT, 2), (L, 2), (NT, 1), (L, 2))
    marks = [i * N for i in range(len(per_checkpoint))]
    risks = [risk(x) for x in per_checkpoint]
    risks[3] = risk(NT, WIND, load_escalated=True)
    risks[4] = risk(NT, (Driver.RAIN, Driver.SNOW))
    risks[7] = risk(NT, (Driver.RAIN,))
    s = summarize(checkpoints(marks), risks, SECONDS_PER_HOUR)
    assert s.no_travel_stretches == (
        NoTravelStretch(
            62.5, 112.5, eta(75), eta(100), (Driver.WIND, Driver.RAIN, Driver.SNOW), True
        ),
        NoTravelStretch(162.5, 187.5, eta(175), eta(175), (Driver.RAIN,), False),
    )
    assert s.first_at[NT] == Place(75.0, eta(75), WIND, True)
    assert s.miles_by_level[NT] == 75


def test_no_travel_stretches_at_the_route_ends() -> None:
    s = route([NT, L, U, NT])
    assert [(x.start_mi, x.end_mi) for x in s.no_travel_stretches] == [(0, 12.5), (62.5, 75)]
    assert s.worst == (NT, Place(0.0, DEPARTURE, WIND, False))


def test_unknown_breaks_a_no_travel_stretch() -> None:
    s = route([NT, U, NT])
    assert len(s.no_travel_stretches) == 2


@pytest.mark.parametrize("duration_s", [-1, math.nan, math.inf])
def test_summarize_rejects_an_invalid_duration(duration_s: float) -> None:
    with pytest.raises(ValueError, match="duration_s"):
        summarize(checkpoints([0, N]), [risk(L), risk(L)], duration_s)


def test_summarize_rejects_missing_or_mismatched_input() -> None:
    with pytest.raises(ValueError, match="at least one checkpoint"):
        summarize([], [], 0)
    with pytest.raises(ValueError):
        summarize(checkpoints([0, N]), [risk(L)], 0)


@pytest.mark.parametrize("marks", [[0.0], [10.0, 10.0]])
def test_summarize_rejects_checkpoints_without_miles(marks: list[float]) -> None:
    with pytest.raises(ValueError, match="positive number of miles"):
        summarize(checkpoints(marks), [risk(L)] * len(marks), 0)


@pytest.mark.parametrize(
    ("miles", "shown"), [(37.54, 37.5), (37.46, 37.5), (37.44, 37.4), (0.04, 0.0)]
)
def test_round_mi(miles: float, shown: float) -> None:
    assert round_mi(miles) == shown


@pytest.mark.parametrize(
    ("seconds", "minutes"), [(0, 0), (29, 0), (30, 1), (31, 1), (90, 2), (150, 3), (3900, 65)]
)
def test_round_minutes(seconds: float, minutes: int) -> None:
    assert round_minutes(seconds) == minutes


@pytest.mark.parametrize(
    ("value", "decimals", "rounded"),
    [
        (2.5, 0, 3),
        (3.5, 0, 4),
        (18.5, 0, 19),
        (18.49, 0, 18),
        (0.125, 2, 0.13),
        (0.145, 2, 0.15),
        (37.45, 1, 37.5),
        (37.25, 1, 37.3),
        (0.585, 2, 0.59),
        (1234.55, 1, 1234.6),
        (0, 2, 0),
    ],
)
def test_round_half_up(value: float, decimals: int, rounded: float) -> None:
    assert round_half_up(value, decimals) == rounded


def test_shown_percentages_and_minutes_come_from_the_summary() -> None:
    s = summary(low=81.5, unknown=18.5, duration_s=150)
    assert s.unknown_pct == 18.5
    assert s.duration_min == 3


@pytest.mark.parametrize(
    ("miles", "shown"),
    [
        (0, 0),
        (0.0001, 0.1),
        (0.04, 0.1),
        (0.05, 0.1),
        (0.06, 0.1),
        (0.14, 0.1),
        (0.15, 0.2),
        (37.46, 37.5),
        (600.04, 600.0),
    ],
)
def test_shown_mi(miles: float, shown: float) -> None:
    assert shown_mi(miles) == shown


@given(st.floats(min_value=0, max_value=10_000))
def test_shown_mi_is_zero_only_for_zero(miles: float) -> None:
    assert (shown_mi(miles) > 0) == (miles > 0)
    assert shown_mi(miles) == max(round_mi(miles), MIN_SHOWN_MI if miles else 0.0)


@pytest.mark.parametrize(
    ("share", "pct"),
    [
        (0, 0),
        (1, 100),
        (0.0004, 0.1),
        (0.001, 0.1),
        (0.185, 18.5),
        (0.5, 50),
        (0.9996, 99.9),
        # 0.10049999... in floating point: the half still rounds up.
        (60.3 / 600, 10.1),
    ],
)
def test_shown_pct(share: float, pct: float) -> None:
    assert shown_pct(share) == pct


@given(st.floats(min_value=0, max_value=1))
def test_shown_pct_is_zero_or_full_only_when_exact(share: float) -> None:
    assert (shown_pct(share) == 0) == (share == 0)
    assert (shown_pct(share) == 100) == (share == 1)


def test_a_tiny_unknown_share_of_a_long_route_shows_as_a_tenth() -> None:
    # 0.001 of 3,000 mi is 0.00003%, but it is not zero miles.
    s = summary(low=2999.999, unknown=0.001)
    assert s.unknown_pct == 0.1


def test_avg_risk_rounds_an_exact_half_up() -> None:
    # 12.5 of 100 known miles Moderate: 0.125 exactly, which round() would send to 0.12.
    s = route([M, L, L, L, L])
    assert s.miles_by_level[M] == 12.5
    assert s.avg_risk == 0.13
