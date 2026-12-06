"""Recommendation order (rule.md §7): each key decides only when every earlier key ties.

In every single-key fixture the losing route is better on all *later* keys and comes first
in label order, so the winner can only have won on the key under test.
"""

import math

import pytest

from tests.domain.decision import DURATION_S, NT, L, M, checkpoints, risk, summary
from truckwx.domain.recommend import (
    DecidingKey,
    Recommendation,
    State,
    deciding_key,
    recommend,
    sort_key,
)
from truckwx.domain.sampling import mile_marks
from truckwx.domain.summary import RouteSummary, shown_mi, summarize
from truckwx.domain.thresholds import DEFAULT_INTERVAL_MI
from truckwx.domain.units import SECONDS_PER_HOUR

FAST, SLOW = 8 * SECONDS_PER_HOUR, 10 * SECONDS_PER_HOUR

# (route A, route B, key): A loses to B on `key` but is better on every later key.
SINGLE_KEY_CASES = {
    DecidingKey.NO_TRAVEL: (
        summary(nt=10, low=590, duration_s=FAST),
        summary(nt=5, severe=50, high=100, low=445, duration_s=SLOW),
    ),
    DecidingKey.SEVERE: (
        summary(nt=5, severe=20, low=575, duration_s=FAST),
        summary(nt=5, severe=10, high=100, low=485, duration_s=SLOW),
    ),
    DecidingKey.HIGH: (
        summary(severe=5, high=20, low=575, duration_s=FAST),
        summary(severe=5, high=10, moderate=300, low=285, duration_s=SLOW),
    ),
    DecidingKey.AVG_RISK: (
        summary(high=10, moderate=100, low=490, duration_s=FAST),
        summary(high=10, moderate=50, low=540, duration_s=SLOW),
    ),
    DecidingKey.DURATION: (
        summary(high=10, moderate=50, low=540, duration_s=SLOW),
        summary(high=10, moderate=50, low=540, duration_s=FAST),
    ),
}


@pytest.mark.parametrize("key", list(SINGLE_KEY_CASES), ids=str)
def test_each_key_decides_when_earlier_keys_tie(key: DecidingKey) -> None:
    a, b = SINGLE_KEY_CASES[key]
    result = recommend([a, b])
    assert (result.order, result.deciding) == ((1, 0), (key,))


@pytest.mark.parametrize("key", list(SINGLE_KEY_CASES), ids=str)
def test_the_winner_does_not_depend_on_input_order(key: DecidingKey) -> None:
    a, b = SINGLE_KEY_CASES[key]
    result = recommend([b, a])
    assert (result.order, result.deciding) == ((0, 1), (key,))


def test_full_tie_keeps_label_order() -> None:
    same = summary(high=10, moderate=50, low=540, duration_s=FAST)
    result = recommend([same, same, same])
    assert result.order == (0, 1, 2)
    assert result.deciding == (DecidingKey.TIE, DecidingKey.TIE)


def test_three_routes_rank_by_the_whole_key() -> None:
    a = summary(nt=5, low=595, duration_s=FAST)
    b = summary(severe=40, low=560, duration_s=SLOW)
    c = summary(severe=40, low=560, duration_s=FAST)
    result = recommend([a, b, c])
    assert result.order == (2, 1, 0)
    assert result.deciding == (DecidingKey.DURATION, DecidingKey.NO_TRAVEL)


MILE_FIELDS = ("nt", "severe", "high")


@pytest.mark.parametrize("field", MILE_FIELDS)
def test_miles_that_round_alike_tie(field: str) -> None:
    # 37.54 and 37.46 both show as 37.5 mi, so the next key (duration) decides for A.
    a = summary(**{field: 37.54}, low=500, duration_s=FAST)
    b = summary(**{field: 37.46}, low=500, duration_s=SLOW)
    result = recommend([b, a])
    assert result.order == (1, 0)
    assert result.deciding == (DecidingKey.DURATION,)


@pytest.mark.parametrize("field", MILE_FIELDS)
def test_miles_compare_at_a_tenth(field: str) -> None:
    # 37.44 shows as 37.4 and 37.46 as 37.5: a tenth of a mile decides against duration.
    a = summary(**{field: 37.44}, low=500, duration_s=SLOW)
    b = summary(**{field: 37.46}, low=500, duration_s=FAST)
    result = recommend([b, a])
    assert result.order == (1, 0)
    assert result.deciding == (DecidingKey(_key_name(field)),)


def _key_name(field: str) -> str:
    return {"nt": "no_travel"}.get(field, field)


def test_severe_rounding_hands_the_decision_to_high_miles() -> None:
    a = summary(severe=37.54, low=500, duration_s=SLOW)
    b = summary(severe=37.46, high=10, low=500, duration_s=FAST)
    result = recommend([b, a])
    assert result.order == (1, 0)
    assert result.deciding == (DecidingKey.HIGH,)


def moderate_route(middle_mi: float, duration_s: float) -> RouteSummary:
    """1,000 mi; the first two checkpoints are Moderate, so avg = (middle_mi / 2 + 500) / 1000."""
    marks = [0, middle_mi, 1000]
    return summarize(checkpoints(marks), [risk(M), risk(M), risk(L)], duration_s)


def test_average_risk_that_rounds_alike_ties() -> None:
    # 0.584 and 0.576 both show as 0.58, so travel time decides for the higher raw average.
    a = moderate_route(168, FAST)
    b = moderate_route(152, SLOW)
    assert a.avg_risk == b.avg_risk == 0.58
    result = recommend([b, a])
    assert result.order == (1, 0)
    assert result.deciding == (DecidingKey.DURATION,)


def test_average_risk_compares_at_a_hundredth() -> None:
    a = moderate_route(148, SLOW)
    b = moderate_route(152, FAST)
    assert (a.avg_risk, b.avg_risk) == (0.57, 0.58)
    result = recommend([b, a])
    assert result.order == (1, 0)
    assert result.deciding == (DecidingKey.AVG_RISK,)


def test_a_route_without_any_forecast_ranks_last() -> None:
    # R5: route A has no known mile and is the fastest, but must not win on average risk.
    a = summary(unknown=600, duration_s=1)
    b = summary(moderate=600, duration_s=SLOW)
    c = summary(moderate=300, low=300, duration_s=SLOW)
    result = recommend([a, b, c])
    assert result.order == (2, 1, 0)
    assert result.deciding == (DecidingKey.AVG_RISK, DecidingKey.NO_FORECAST)
    assert result.state is State.RECOMMENDED
    assert result.low_confidence


def test_no_forecast_ranks_after_routes_with_severe_and_high_miles() -> None:
    # A-16 beats the bare sort key: A's 0 Severe/High miles are not known to be safe.
    a = summary(unknown=600, duration_s=1)
    b = summary(severe=50, low=550)
    c = summary(high=50, low=550)
    result = recommend([a, b, c])
    assert result.order == (2, 1, 0)
    assert result.deciding == (DecidingKey.SEVERE, DecidingKey.NO_FORECAST)


def test_no_forecast_ranks_after_no_travel_miles() -> None:
    result = recommend([summary(unknown=600), summary(nt=600)])
    assert result.order == (1, 0)
    assert result.deciding == (DecidingKey.NO_FORECAST,)
    # A route with No Travel miles is never "Recommended" (FR-15).
    assert result.state is State.LEAST_RISK


def test_no_travel_winner_is_least_risk_beside_a_no_forecast_route() -> None:
    result = recommend([summary(unknown=500), summary(nt=75, low=425), summary(nt=125, low=375)])
    assert result.order == (1, 2, 0)
    assert result.state is State.LEAST_RISK


def test_a_clear_route_beside_a_no_forecast_route_is_recommended() -> None:
    result = recommend([summary(unknown=500), summary(low=500), summary(nt=125, low=375)])
    assert result.order == (1, 2, 0)
    assert result.state is State.RECOMMENDED


def test_partial_forecast_still_ranks_on_its_known_miles() -> None:
    # Only a route with no known mile at all is set apart; 1 known Low mile is enough.
    result = recommend([summary(severe=50, low=550), summary(low=1, unknown=599)])
    assert result.order == (1, 0)
    assert result.deciding == (DecidingKey.SEVERE,)


def test_sort_key_puts_no_forecast_first() -> None:
    assert sort_key(summary(unknown=100), 2) == (True, 0, 0, 0, math.inf, DURATION_S, 2)
    assert sort_key(summary(nt=1.26, severe=2.34, high=3.46, low=10, avg=1.23), 0) == (
        False,
        1.3,
        2.3,
        3.5,
        1.23,
        DURATION_S,
        0,
    )


@pytest.mark.parametrize(
    ("other", "key"),
    [
        ((True, 0, 0, 0, 0, 0, 1), DecidingKey.NO_FORECAST),
        ((False, 1, 0, 0, 0, 0, 1), DecidingKey.NO_TRAVEL),
        ((False, 0, 1, 0, 0, 0, 1), DecidingKey.SEVERE),
        ((False, 0, 0, 1, 0, 0, 1), DecidingKey.HIGH),
        ((False, 0, 0, 0, 1, 0, 1), DecidingKey.AVG_RISK),
        ((False, 0, 0, 0, 0, 1, 1), DecidingKey.DURATION),
        ((False, 0, 0, 0, 0, 0, 1), DecidingKey.TIE),
        ((True, 1, 1, 1, 1, 1, 1), DecidingKey.NO_FORECAST),
    ],
)
def test_deciding_key_is_the_first_differing_field(
    other: tuple[bool, float, float, float, float, float, int], key: DecidingKey
) -> None:
    assert deciding_key((False, 0, 0, 0, 0, 0, 0), other) is key


def test_all_routes_with_no_travel_is_least_risk() -> None:
    routes = [summary(nt=n, low=600 - n) for n in (10, 5, 20)]
    result = recommend(routes)
    assert result.state is State.LEAST_RISK
    assert result.order == (1, 0, 2)


@pytest.mark.parametrize(("length_mi", "raw_nt_mi"), [(600.08, 0.04), (600.12, 0.06)])
def test_least_risk_uses_the_shown_no_travel_miles(length_mi: float, raw_nt_mi: float) -> None:
    # Only the destination is No Travel: it owns half the 0.08 (or 0.12) mi final gap, which
    # shows and ranks as 0.1 mi, never as a clean 0.
    marks = mile_marks(length_mi, DEFAULT_INTERVAL_MI)
    a = summarize(
        checkpoints(marks), [risk(L)] * (len(marks) - 1) + [risk(NT)], 10 * SECONDS_PER_HOUR
    )
    assert a.miles_by_level[NT] == pytest.approx(raw_nt_mi)
    # Below and above the 0.05 rounding half: both show as 0.1 mi.
    assert shown_mi(a.miles_by_level[NT]) == 0.1
    assert len(a.no_travel_stretches) == 1
    result = recommend([a, summary(nt=25, low=575), summary(nt=50, low=550)])
    assert result.state is State.LEAST_RISK
    assert result.order[0] == 0


def test_one_route_without_no_travel_is_recommended() -> None:
    routes = [summary(nt=10, low=590), summary(severe=100, low=500), summary(nt=5, low=595)]
    result = recommend(routes)
    assert result.state is State.RECOMMENDED
    assert result.order[0] == 1


def test_every_checkpoint_unknown_withholds_and_ranks_by_travel_time() -> None:
    routes = [summary(unknown=600, duration_s=d) for d in (SLOW, FAST, SLOW + 1)]
    result = recommend(routes)
    assert result.state is State.WITHHELD
    assert result.order == (1, 0, 2)
    assert result.deciding == (DecidingKey.DURATION, DecidingKey.DURATION)


def test_one_known_route_is_not_withheld() -> None:
    routes = [summary(unknown=600), summary(unknown=599, low=1)]
    assert recommend(routes).state is State.RECOMMENDED


@pytest.mark.parametrize(
    ("unknown_mi", "low_confidence"), [(0, False), (60, False), (60.6, True), (590, True)]
)
def test_low_confidence_above_ten_percent_unknown_on_any_route(
    unknown_mi: float, low_confidence: bool
) -> None:
    # The flagged route is the runner-up: any route counts, not just the winner.
    routes = [summary(low=600), summary(high=10, low=590 - unknown_mi, unknown=unknown_mi)]
    result = recommend(routes)
    assert result.order[0] == 0
    assert result.low_confidence is low_confidence


@pytest.mark.parametrize(
    ("length_mi", "unknown_mi"),
    [(100.7, 10.07), (0.7, 0.07), (600, 60), (612.3, 61.23), (2817.9, 281.79), (10.3, 1.03)],
)
def test_exactly_ten_percent_unknown_is_never_low_confidence(
    length_mi: float, unknown_mi: float
) -> None:
    # 10.07 of 100.7 mi divides to 0.10000000000000002 in floating point.
    exact = summary(low=length_mi - unknown_mi, unknown=unknown_mi)
    assert not recommend([exact]).low_confidence
    over = summary(low=length_mi - unknown_mi * 1.01, unknown=unknown_mi * 1.01)
    assert recommend([over]).low_confidence


@pytest.mark.parametrize(
    ("length_mi", "unknown_mi", "shown", "low_confidence"),
    [
        (100, 10.04, 10.0, False),
        (100, 10.05, 10.1, True),
        (100, 10.1, 10.1, True),
        # 60.3 / 600 is 0.10049999... in floating point; it is 10.05% and shows as 10.1%.
        (600, 60.3, 10.1, True),
        (600, 60.24, 10.0, False),
        # 10.049999...% in floating point, still 10.05%: a plain round() would show 10.0%.
        (640, 64.32, 10.1, True),
        (20, 2.01, 10.1, True),
        (80, 8.04, 10.1, True),
        (700, 70.35, 10.1, True),
    ],
)
def test_low_confidence_is_decided_on_the_shown_percentage(
    length_mi: float, unknown_mi: float, shown: float, low_confidence: bool
) -> None:
    s = summary(low=length_mi - unknown_mi, unknown=unknown_mi)
    assert s.unknown_pct == shown
    assert recommend([s]).low_confidence is low_confidence


def test_a_single_route() -> None:
    assert recommend([summary(low=100)]) == Recommendation((0,), State.RECOMMENDED, False, ())


def test_no_routes() -> None:
    routes: list[RouteSummary] = []
    with pytest.raises(ValueError, match="no routes"):
        recommend(routes)


def _destination_only_no_travel() -> RouteSummary:
    # QA round 3: 600.08 mi at 25-mi checkpoints, only the destination (0.04 mi) No Travel.
    marks = mile_marks(600.08, DEFAULT_INTERVAL_MI)
    risks = [risk(L)] * (len(marks) - 1) + [risk(NT)]
    return summarize(checkpoints(marks), risks, 10 * SECONDS_PER_HOUR)


def test_a_tiny_no_travel_stretch_loses_to_a_clean_slower_route() -> None:
    a = _destination_only_no_travel()
    b = summary(low=600, duration_s=11 * SECONDS_PER_HOUR)
    result = recommend([a, b])
    assert result.order == (1, 0)
    assert result.deciding == (DecidingKey.NO_TRAVEL,)
    assert result.state is State.RECOMMENDED


def test_a_tiny_no_travel_stretch_beside_a_no_forecast_route_is_least_risk() -> None:
    result = recommend([summary(unknown=600, duration_s=1), _destination_only_no_travel()])
    assert result.order == (1, 0)
    assert result.state is State.LEAST_RISK
