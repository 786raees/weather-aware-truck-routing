import re
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from tests.domain.decision import NT, H, L, M, S, U, checkpoints, levels, risk, route, summary
from truckwx.domain.explain import MAX_REASONS, Explanation, explain
from truckwx.domain.recommend import DecidingKey, Recommendation, State, recommend
from truckwx.domain.risk import Classification, Driver, RiskLevel
from truckwx.domain.sampling import mile_marks
from truckwx.domain.summary import Place, RouteSummary, round_mi, shown_mi, summarize
from truckwx.domain.thresholds import DEFAULT_INTERVAL_MI
from truckwx.domain.units import MINUTES_PER_HOUR, SECONDS_PER_HOUR

SNAPSHOTS = Path(__file__).parent / "snapshots"
TZ = ZoneInfo("America/Chicago")
INTERVAL_MI = DEFAULT_INTERVAL_MI
LOAD_LB = 42_000

# Each value is a list of routes A, B, C, ...: (checkpoint level runs, extra minutes).
FIXTURES: dict[str, list[tuple[list[RiskLevel | None], float]]] = {
    "no_travel": [
        (levels((L, 8), (NT, 3), (L, 10)), 0),
        (levels((L, 5), (S, 4), (L, 12)), 22),
        (levels((L, 3), (NT, 1), (H, 2), (L, 15)), 10),
    ],
    "severe": [
        (levels((L, 4), (S, 3), (L, 14)), 0),
        (levels((L, 6), (S, 1), (H, 4), (L, 10)), 15),
        (levels((L, 2), (S, 5), (L, 14)), -5),
    ],
    "high": [
        (levels((L, 4), (H, 4), (L, 13)), 0),
        (levels((L, 10), (H, 2), (M, 4), (L, 5)), 95),
        (levels((L, 1), (H, 6), (L, 14)), 95),  # as slow as the winner
    ],
    "avg_risk": [
        (levels((L, 5), (M, 6), (L, 10)), 0),
        (levels((L, 8), (M, 2), (L, 11)), 8),
        (levels((L, 2), (M, 8), (L, 11)), -12),
    ],
    "no_forecast": [
        (levels((U, 21)), -30),
        (levels((L, 10), (M, 1), (L, 10)), 0),
    ],
    # Ruling A: no forecast ranks after Severe and High miles, and gets no weather claim.
    "no_forecast_last": [
        (levels((U, 21)), -30),
        (levels((L, 5), (S, 2), (L, 14)), 0),
        (levels((L, 5), (H, 2), (L, 14)), 10),
    ],
    "duration": [
        (levels((L, 5), (M, 2), (L, 14)), 20),
        (levels((L, 5), (M, 2), (L, 14)), 0),
        (levels((L, 5), (M, 2), (L, 14)), 47),
    ],
    "duration_then_severe": [
        (levels((L, 5), (M, 2), (L, 14)), 0.25),
        (levels((L, 5), (M, 2), (L, 14)), 0),
        (levels((L, 5), (S, 2), (L, 14)), -40),
    ],
    "tie": [
        (levels((L, 5), (M, 2), (L, 14)), 0),
        (levels((L, 5), (M, 2), (L, 14)), 0),
        (levels((L, 5), (M, 2), (L, 14)), 0),
    ],
    "withheld": [
        (levels((U, 21)), 0),
        (levels((U, 21)), -15),
        (levels((U, 21)), 20),
    ],
    "least_risk": [
        (levels((L, 3), (NT, 2), (L, 16)), 0),
        (levels((L, 3), (NT, 1), (L, 17)), 25),
        (levels((NT, 1), (S, 3), (L, 17)), -10),
    ],
    # Ruling 1, round 2: the best forecast route has No Travel miles, A has no forecast.
    "least_risk_no_forecast": [
        (levels((U, 21)), 0),
        (levels((L, 5), (NT, 3), (L, 13)), 0),
        (levels((L, 5), (NT, 5), (L, 11)), 0),
    ],
    "single": [(levels((L, 4), (H, 1), (L, 16)), 0)],
    # 10-mi checkpoints, 500 mi: 5 mi at each end, 10 mi per inner checkpoint.
    "coverage": [
        (levels((L, 5), (U, 1), (L, 5), (H, 1), (L, 39)), 0),  # 2% UNKNOWN, runner-up
        (levels((L, 10), (U, 9), (L, 32)), 30),  # 18% UNKNOWN, the winner
        (levels((L, 5), (U, 3), (L, 5), (S, 1), (L, 37)), 0),
        (levels((L, 5), (U, 3), (L, 5), (NT, 1), (L, 37)), 0),
    ],
    "coverage_best_on_winner": [
        (levels((L, 5), (U, 9), (L, 5), (H, 1), (L, 31)), 0),
        (levels((L, 10), (U, 1), (L, 40)), 30),
    ],
}
INTERVALS = {"coverage": 10, "coverage_best_on_winner": 10}
# Checkpoints whose cause is not plain wind: (fixture, route index) -> {checkpoint: risk}.
CAUSES: dict[tuple[str, int], dict[int, Classification]] = {
    ("no_travel", 0): {8: risk(NT, (Driver.WIND,), load_escalated=True)},
    ("no_travel", 2): {3: risk(NT, (Driver.RAIN, Driver.SNOW))},
    ("severe", 0): {4: risk(S, (Driver.SNOW,))},
    ("avg_risk", 2): {2: risk(M, (Driver.RAIN,))},
}


def build(name: str) -> tuple[list[RouteSummary], Explanation, Recommendation]:
    interval = INTERVALS.get(name, INTERVAL_MI)
    summaries = [
        route(lv, interval, extra, causes=CAUSES.get((name, i), {}))
        for i, (lv, extra) in enumerate(FIXTURES[name])
    ]
    recommendation = recommend(summaries)
    result = explain(summaries, recommendation, interval, LOAD_LB, TZ)
    return summaries, result, recommendation


def render(result: Explanation) -> str:
    return "\n".join([result.headline, *(f"- {r}" for r in result.reasons), result.basis, ""])


@pytest.mark.parametrize("name", list(FIXTURES))
def test_explanation_matches_its_snapshot(name: str) -> None:
    _, result, _ = build(name)
    expected = (SNAPSHOTS / f"explain_{name}.txt").read_text(encoding="utf-8")
    assert render(result) == expected


@pytest.mark.parametrize(
    ("name", "factor"),
    [
        ("no_travel", "fewer miles rated No Travel than Route C"),
        ("severe", "fewer miles rated Severe than Route A"),
        ("high", "fewer miles rated High than Route A"),
        ("avg_risk", "a lower average risk than Route A"),
        ("no_forecast", "Route B is recommended: it is the only route with a forecast."),
        ("no_forecast_last", "fewer miles rated Severe than Route B"),
        ("duration", "All routes have the same weather risk; Route B is fastest."),
        ("duration_then_severe", "the same weather risk as Route A and is faster"),
        ("tie", "the same weather risk and travel time as Route B and is listed first"),
    ],
)
def test_headline_names_the_deciding_factor(name: str, factor: str) -> None:
    _, result, recommendation = build(name)
    assert recommendation.state is State.RECOMMENDED
    assert factor in result.headline
    assert "Recommended" not in result.headline


@pytest.mark.parametrize("name", list(FIXTURES))
def test_no_weather_claim_about_a_route_without_forecast(name: str) -> None:
    summaries, result, _ = build(name)
    for i, s in enumerate(summaries):
        if s.avg_risk is not None:
            continue
        label = f"Route {chr(ord('A') + i)}"
        assert label not in result.headline
        for reason in result.reasons:
            m = NO_FORECAST_REASON.fullmatch(reason)
            assert label not in reason or (m and f"Route {m['lo']}" == label), reason


def test_no_forecast_route_ranks_after_severe_and_high() -> None:
    _, result, recommendation = build("no_forecast_last")
    assert recommendation.order == (2, 1, 0)
    assert "Route A" not in result.headline
    assert result.reasons[-1].startswith("Route A has no forecast for any of its miles.")


def test_basis_sentence() -> None:
    _, result, _ = build("severe")
    assert result.basis == "Based on 25-mi checkpoints and a 42,000 lb load."


def test_withheld_wording() -> None:
    _, result, recommendation = build("withheld")
    assert recommendation.state is State.WITHHELD
    assert result.headline == "Weather unavailable — routes shown by travel time only."
    assert result.reasons == ()
    assert result.basis == "Based on 25-mi checkpoints and a 42,000 lb load."


def test_least_risk_headline_never_names_the_no_forecast_route() -> None:
    # AC 7: A all UNKNOWN, B 100% No Travel.
    summaries = [route(levels((U, 21))), route(levels((NT, 21)))]
    recommendation = recommend(summaries)
    assert recommendation.state is State.LEAST_RISK
    result = explain(summaries, recommendation, INTERVAL_MI, LOAD_LB, TZ)
    assert result.headline == (
        "No route with a forecast is clear of No Travel conditions at this departure time. "
        "Route B has the least risk of the routes with a forecast."
    )
    assert [r for r in result.reasons if "Route A" in r] == [
        "Route A has no forecast for any of its miles. Both take 8 h 20 min."
    ]


def test_least_risk_wording_beside_a_no_forecast_route() -> None:
    _, result, recommendation = build("least_risk_no_forecast")
    assert recommendation.state is State.LEAST_RISK
    assert result.headline == (
        "No route with a forecast is clear of No Travel conditions at this departure time. "
        "Route B has the least risk: it has fewer miles rated No Travel than Route C."
    )


def test_least_risk_wording() -> None:
    _, result, recommendation = build("least_risk")
    assert recommendation.state is State.LEAST_RISK
    assert result.headline.startswith("No route is safe to drive at this departure time. ")
    assert "Route C has the least risk: it has fewer miles rated No Travel" in result.headline
    assert "recommended" not in result.headline.lower()


def test_coverage_reason_is_kept_beyond_the_reason_cap() -> None:
    _, result, _ = build("coverage")
    assert len(result.reasons) == MAX_REASONS + 1
    assert result.reasons[-1] == "Route B has 18% of miles without forecast (Route A: 2%)."


def test_no_coverage_reason_when_the_winner_has_the_best_coverage() -> None:
    summaries, result, _ = build("coverage_best_on_winner")
    assert [s.unknown_pct for s in summaries] == [18, 2]
    assert not any("without forecast" in r for r in result.reasons)


def test_reasons_are_capped_at_three_by_rank() -> None:
    per_checkpoint = levels((L, 4), (H, 1), (L, 16))
    summaries = [route(per_checkpoint, INTERVAL_MI, extra) for extra in (40, 0, 10, 20, 30)]
    recommendation = recommend(summaries)
    result = explain(summaries, recommendation, INTERVAL_MI, LOAD_LB, TZ)
    assert recommendation.order == (1, 2, 3, 4, 0)
    assert [r[:7] for r in result.reasons] == ["Route C", "Route D", "Route E"]


@pytest.mark.parametrize(
    ("extra_minutes", "longer"), [(0.25, "under a minute longer"), (1, "1 min longer")]
)
def test_small_travel_time_differences(extra_minutes: float, longer: str) -> None:
    per_checkpoint = levels((L, 21))
    summaries = [route(per_checkpoint, INTERVAL_MI, extra) for extra in (extra_minutes, 0)]
    result = explain(summaries, recommend(summaries), INTERVAL_MI, LOAD_LB, TZ)
    assert result.reasons == (f"Route A has the same weather risk and is {longer}.",)


# --- Every number in the text is a summary value at the precision it is shown at (AC 11).

NUM = r"[\d,]+(?:\.\d+)?"
DURATION = r"(?:(?P<{0}h>\d+) h (?P<{0}m>\d{{2}}) min|(?P<{0}only>\d+) min)"
TIME = r"(?P<time>\w{3} \d{1,2}:\d{2} [AP]M [A-Z]{3,4}), (?P<cause>[a-z ]+)"
TRADE_OFF = (
    rf"(?:Route (?P<tw>[A-Z]) is {DURATION.format('lg')} longer\."
    rf"|Route (?P<fw>[A-Z]) is also {DURATION.format('fa')} faster\."
    rf"|Both take {DURATION.format('bo')}\.)"
)
MILES_REASON = re.compile(
    rf"Route (?P<lo>[A-Z]) has (?P<lost>{NUM}) mi rated (?P<level>[A-Za-z ]+), "
    rf"first at mile (?P<mile>{NUM}) \({TIME}\), against (?P<won>{NUM}) mi on "
    rf"Route (?P<w>[A-Z])\. {TRADE_OFF}"
)
AVG_REASON = re.compile(
    rf"Route (?P<lo>[A-Z]) has an average risk of (?P<lost>{NUM}) against (?P<won>{NUM}) on "
    rf"Route (?P<w>[A-Z]), and reaches (?P<level>[A-Za-z ]+) at mile (?P<mile>{NUM}) "
    rf"\({TIME}\)\. {TRADE_OFF}"
)
NO_FORECAST_REASON = re.compile(
    rf"Route (?P<lo>[A-Z]) has no forecast for any of its miles\. {TRADE_OFF}"
)
DURATION_REASON = re.compile(
    rf"Route (?P<lo>[A-Z]) has the same weather risk and is {DURATION.format('dr')} longer\."
)
NUMBERLESS_REASON = re.compile(
    r"Route [A-Z] has the same weather risk (?:and is under a minute longer|and travel time "
    r"as Route [A-Z], which is listed first)\."
)
COVERAGE_REASON = re.compile(
    r"Route (?P<w>[A-Z]) has (?P<wp>\d+(?:\.\d)?)% of miles without forecast "
    r"\(Route (?P<o>[A-Z]): (?P<op>\d+(?:\.\d)?)%\)\."
)
LEVELS = {"No Travel": NT, "Severe": S, "High": H, "Moderate": M}


def _num(text: str) -> float:
    return float(text.replace(",", ""))


def _minutes(match: re.Match[str], prefix: str) -> int | None:
    if match[f"{prefix}only"] is not None:
        return int(match[f"{prefix}only"])
    if match[f"{prefix}h"] is not None:
        return int(match[f"{prefix}h"]) * MINUTES_PER_HOUR + int(match[f"{prefix}m"])
    return None


def _shown_minutes(s: RouteSummary) -> int:
    return s.duration_min


def _shown_time(t: datetime) -> str:
    local = t.astimezone(TZ)
    meridiem = "AM" if local.hour < 12 else "PM"
    return f"{local:%a} {local.hour % 12 or 12}:{local:%M} {meridiem} {local:%Z}"


def _shown_cause(place: Place) -> str:
    causes = " and ".join(d.value for d in place.drivers)
    return causes + (" with the load rule" if place.load_escalated else "")


def _check_trade_off(m: re.Match[str], won: RouteSummary, lost: RouteSummary, w: str) -> None:
    if m["tw"]:
        assert m["tw"] == w
        assert _minutes(m, "lg") == _shown_minutes(won) - _shown_minutes(lost) > 0
    elif m["fw"]:
        assert m["fw"] == w
        assert _minutes(m, "fa") == _shown_minutes(lost) - _shown_minutes(won) > 0
    else:
        assert _minutes(m, "bo") == _shown_minutes(won) == _shown_minutes(lost)


@pytest.mark.parametrize("name", list(FIXTURES))
def test_every_number_in_the_text_is_a_shown_summary_value(name: str) -> None:
    summaries, result, recommendation = build(name)
    by_label = {chr(ord("A") + i): s for i, s in enumerate(summaries)}
    winner_label = chr(ord("A") + recommendation.order[0])
    winner = by_label[winner_label]
    assert not re.search(r"\d", result.headline)
    for reason in result.reasons:
        if m := MILES_REASON.fullmatch(reason):
            level = LEVELS[m["level"]]
            won, lost = by_label[m["w"]], by_label[m["lo"]]
            assert won is winner
            assert _num(m["lost"]) == shown_mi(lost.miles_by_level[level])
            assert _num(m["won"]) == shown_mi(won.miles_by_level[level])
            assert _num(m["mile"]) == round_mi(lost.first_at[level].mile)
            assert m["time"] == _shown_time(lost.first_at[level].eta)
            assert m["cause"] == _shown_cause(lost.first_at[level])
            _check_trade_off(m, winner, by_label[m["lo"]], winner_label)
        elif m := AVG_REASON.fullmatch(reason):
            won, lost = by_label[m["w"]], by_label[m["lo"]]
            assert won is winner
            assert lost.worst is not None
            level, place = lost.worst
            assert (_num(m["lost"]), _num(m["won"])) == (lost.avg_risk, won.avg_risk)
            assert LEVELS[m["level"]] is level
            assert _num(m["mile"]) == round_mi(place.mile)
            assert m["time"] == _shown_time(place.eta)
            assert m["cause"] == _shown_cause(place)
            _check_trade_off(m, winner, by_label[m["lo"]], winner_label)
        elif m := NO_FORECAST_REASON.fullmatch(reason):
            assert by_label[m["lo"]].avg_risk is None
            _check_trade_off(m, winner, by_label[m["lo"]], winner_label)
        elif m := DURATION_REASON.fullmatch(reason):
            lost = by_label[m["lo"]]
            assert _minutes(m, "dr") == _shown_minutes(lost) - _shown_minutes(winner)
        elif m := COVERAGE_REASON.fullmatch(reason):
            # The same percentage the route card shows.
            for label, pct in ((m["w"], m["wp"]), (m["o"], m["op"])):
                assert float(pct) == by_label[label].unknown_pct
        else:
            assert NUMBERLESS_REASON.fullmatch(reason), reason
    interval = INTERVALS.get(name, INTERVAL_MI)
    assert result.basis == f"Based on {interval}-mi checkpoints and a {LOAD_LB:,} lb load."


def test_times_name_the_zone_in_daylight_time() -> None:
    july = datetime(2026, 7, 7, 14, 0, tzinfo=UTC)
    summaries = [
        route(levels((L, 3), (S, 1), (L, 17)), departure=july),
        route(levels((L, 21)), departure=july),
    ]
    result = explain(summaries, recommend(summaries), INTERVAL_MI, LOAD_LB, TZ)
    assert "first at mile 75 (Tue 10:15 AM CDT, wind)" in result.reasons[0]


@pytest.mark.parametrize(
    ("winner_unknown", "other_unknown", "sentence"),
    [
        # The same percentage the route cards show: one decimal, a whole one drops ".0".
        (18, 2, "Route B has 18% of miles without forecast (Route A: 2%)."),
        (10.4, 9.6, "Route B has 10.4% of miles without forecast (Route A: 9.6%)."),
        (0.4, 0, "Route B has 0.4% of miles without forecast (Route A: 0%)."),
        (10.6, 9.6, "Route B has 10.6% of miles without forecast (Route A: 9.6%)."),
        (10.46, 9.4, "Route B has 10.5% of miles without forecast (Route A: 9.4%)."),
        # A half rounds up: 18.25% shows as 18.3%, and 2.49996% as 2.5%.
        (18.25, 2, "Route B has 18.3% of miles without forecast (Route A: 2%)."),
        (2.49996, 1.5, "Route B has 2.5% of miles without forecast (Route A: 1.5%)."),
        # Any extra UNKNOWN miles on the winner are disclosed (FR-14 "always").
        (0.04, 0, "Route B has 0.1% of miles without forecast (Route A: 0%)."),
        (99.6, 0, "Route B has 99.6% of miles without forecast (Route A: 0%)."),
        (99.96, 0, "Route B has 99.9% of miles without forecast (Route A: 0%)."),
        (18, 0.4, "Route B has 18% of miles without forecast (Route A: 0.4%)."),
        (0.04, 0.04, None),
        (9.6, 9.6, None),
        # Shares that show alike at a tenth are not disclosed.
        (50.04, 50, None),
        (10.04, 10, None),
        (10.04, 10.01, None),
    ],
)
def test_coverage_is_compared_at_a_tenth_of_a_percent(
    winner_unknown: float, other_unknown: float, sentence: str | None
) -> None:
    # 100 mi routes: A loses on its 1 High mile, B wins with more miles without forecast.
    a = summary(high=1, low=99 - other_unknown, unknown=other_unknown)
    b = summary(low=100 - winner_unknown, unknown=winner_unknown)
    result = explain([a, b], recommend([a, b]), INTERVAL_MI, LOAD_LB, TZ)
    coverage = [r for r in result.reasons if "without forecast" in r]
    assert coverage == ([sentence] if sentence else [])


def test_a_naive_eta_is_rejected() -> None:
    a = route(levels((L, 3), (S, 1), (L, 17)))
    naive = Place(75.0, datetime(2026, 12, 8, 15, 15), (Driver.WIND,), False)
    a = replace(a, first_at={**a.first_at, S: naive})
    summaries = [a, route(levels((L, 21)))]
    with pytest.raises(ValueError, match="naive datetime"):
        explain(summaries, recommend(summaries), INTERVAL_MI, LOAD_LB, TZ)


def test_a_tiny_no_travel_stretch_is_named_not_hidden() -> None:
    # QA round 3: the destination's 0.04 mi of No Travel shows as 0.1 mi.
    marks = mile_marks(600.08, DEFAULT_INTERVAL_MI)
    risks = [risk(L)] * (len(marks) - 1) + [risk(NT)]
    a = summarize(checkpoints(marks), risks, 10 * SECONDS_PER_HOUR)
    b = route(levels((L, 25)), extra_minutes=60)
    result = explain([a, b], recommend([a, b]), INTERVAL_MI, LOAD_LB, TZ)
    assert result.headline == (
        "Route B is recommended: it has fewer miles rated No Travel than Route A."
    )
    assert result.reasons[0].startswith(
        "Route A has 0.1 mi rated No Travel, first at mile 600.1 (Tue 6:00 PM CST, wind), "
        "against 0 mi on Route B."
    )


def test_the_winners_tiny_amount_shows_as_a_tenth_of_a_mile() -> None:
    # The winner's only Severe checkpoint is its destination, owning 0.04 mi.
    marks = mile_marks(600.08, DEFAULT_INTERVAL_MI)
    risks = [risk(L)] * (len(marks) - 1) + [risk(S)]
    b = summarize(checkpoints(marks), risks, 10 * SECONDS_PER_HOUR)
    a = route(levels((L, 5), (S, 1), (L, 19)))
    result = explain([a, b], recommend([a, b]), INTERVAL_MI, LOAD_LB, TZ)
    assert (
        result.headline == "Route B is recommended: it has fewer miles rated Severe than Route A."
    )
    assert result.reasons[0].startswith("Route A has 25 mi rated Severe, ")
    assert "against 0.1 mi on Route B." in result.reasons[0]


def test_a_tie_with_the_runner_up_names_the_tie_even_if_a_later_route_is_slower() -> None:
    # deciding == (TIE, DURATION): the headline is about the runner-up, not "fastest".
    same = levels((L, 5), (M, 2), (L, 14))
    summaries = [route(same), route(same), route(same, extra_minutes=30)]
    recommendation = recommend(summaries)
    assert recommendation.deciding == (DecidingKey.TIE, DecidingKey.DURATION)
    result = explain(summaries, recommendation, INTERVAL_MI, LOAD_LB, TZ)
    assert result.headline == (
        "Route A is recommended: it has the same weather risk and travel time as Route B "
        "and is listed first."
    )


def test_a_mile_marker_at_a_half_rounds_up() -> None:
    # The Severe checkpoint sits at mile 37.25, which shows as 37.3 (half up), not 37.2.
    a = summarize(
        checkpoints([0, 12.5, 37.25, 60]), [risk(L), risk(L), risk(S), risk(L)], SECONDS_PER_HOUR
    )
    b = summarize(checkpoints([0, 30, 60]), [risk(L)] * 3, SECONDS_PER_HOUR)
    result = explain([a, b], recommend([a, b]), INTERVAL_MI, LOAD_LB, TZ)
    assert "first at mile 37.3 (" in result.reasons[0]


def test_coverage_is_compared_with_every_other_route() -> None:
    # 100 mi routes: B wins with 5% UNKNOWN; the runner-up A has more (10%), C has none.
    a = summary(high=1, low=89, unknown=10)
    b = summary(low=95, unknown=5)
    c = summary(severe=1, low=99)
    recommendation = recommend([a, b, c])
    assert recommendation.order == (1, 0, 2)
    result = explain([a, b, c], recommendation, INTERVAL_MI, LOAD_LB, TZ)
    assert result.reasons[-1] == "Route B has 5% of miles without forecast (Route C: 0%)."


@pytest.mark.parametrize(
    ("departure_utc_hour", "clock"), [(6, "12:00 AM"), (18, "12:00 PM"), (17, "11:00 AM")]
)
def test_times_around_midnight_and_noon(departure_utc_hour: int, clock: str) -> None:
    # 06:00 UTC is midnight in Chicago in December; A's Severe risk starts at departure.
    departure = datetime(2026, 12, 8, departure_utc_hour, 0, tzinfo=UTC)
    a = route(levels((S, 1), (L, 20)), departure=departure)
    b = route(levels((L, 21)), departure=departure)
    result = explain([a, b], recommend([a, b]), INTERVAL_MI, LOAD_LB, TZ)
    assert f"first at mile 0 (Tue {clock} CST, wind)" in result.reasons[0]


def test_an_hour_and_single_digit_minutes() -> None:
    a = route(levels((L, 4), (S, 1), (L, 16)))
    b = route(levels((L, 21)), extra_minutes=65)
    result = explain([a, b], recommend([a, b]), INTERVAL_MI, LOAD_LB, TZ)
    assert result.reasons[0].endswith("Route B is 1 h 05 min longer.")


def test_miles_above_a_thousand_use_a_thousands_separator() -> None:
    a = summary(severe=1250, low=750)
    b = summary(severe=1000.5, low=999.5)
    result = explain([a, b], recommend([a, b]), INTERVAL_MI, LOAD_LB, TZ)
    assert result.reasons[0].startswith("Route A has 1,250 mi rated Severe, ")
    assert "against 1,000.5 mi on Route B." in result.reasons[0]


def test_coverage_compares_shares_of_routes_of_different_lengths() -> None:
    # A: 400 mi, 8 mi (2%) UNKNOWN; B: 100 mi, 5 mi (5%); C: 50 mi, 5 mi (10%).
    a = summary(high=1, low=391, unknown=8)
    b = summary(low=95, unknown=5)
    c = summary(severe=1, low=44, unknown=5)
    recommendation = recommend([a, b, c])
    assert recommendation.order == (1, 0, 2)
    result = explain([a, b, c], recommendation, INTERVAL_MI, LOAD_LB, TZ)
    assert result.reasons[-1] == "Route B has 5% of miles without forecast (Route A: 2%)."


@pytest.mark.parametrize(("runner_up_unknown", "third_unknown"), [(2, 2), (2.04, 2)])
def test_coverage_names_the_higher_ranked_route_on_a_shown_tie(
    runner_up_unknown: float, third_unknown: float
) -> None:
    # 100 mi routes ranked B, C, A. C and A show the same 2.0%: an exact tie, or a tie at the
    # shown tenth where A's raw share is lower. Either way the sentence names C.
    a = summary(severe=1, low=99 - third_unknown, unknown=third_unknown)
    b = summary(low=95, unknown=5)
    c = summary(high=1, low=99 - runner_up_unknown, unknown=runner_up_unknown)
    recommendation = recommend([a, b, c])
    assert recommendation.order == (1, 2, 0)
    result = explain([a, b, c], recommendation, INTERVAL_MI, LOAD_LB, TZ)
    assert result.reasons[-1] == "Route B has 5% of miles without forecast (Route C: 2%)."


def test_the_average_risk_reason_shows_the_half_rounded_up() -> None:
    a = route([M, L, L, L, L])
    b = route([L] * 5)
    result = explain([a, b], recommend([a, b]), INTERVAL_MI, LOAD_LB, TZ)
    assert result.reasons[0].startswith("Route A has an average risk of 0.13 against 0.00 ")
