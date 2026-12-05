"""Boundary tests for rule.md section 7 (STORY-03 AC 1-6)."""

import math
from dataclasses import replace
from typing import Any

import pytest

from truckwx.domain.classify import (
    WeatherSample,
    classify,
    classify_rain,
    classify_snow,
    classify_wind,
)
from truckwx.domain.risk import Classification, Driver, RiskLevel, UnknownReason
from truckwx.domain.thresholds import CHECKPOINT_INTERVALS_MI, DEFAULT_INTERVAL_MI

LOW = RiskLevel.LOW
MODERATE = RiskLevel.MODERATE
HIGH = RiskLevel.HIGH
SEVERE = RiskLevel.SEVERE
NO_TRAVEL = RiskLevel.NO_TRAVEL


@pytest.mark.parametrize(
    ("mph", "expected"),
    [
        (24.9, LOW),
        (25, MODERATE),
        (34.9, MODERATE),
        (35, HIGH),
        (44.9, HIGH),
        (45, SEVERE),
        (54.9, SEVERE),
        (55, NO_TRAVEL),
    ],
)
def test_wind_bands_without_load(mph: float, expected: RiskLevel) -> None:
    level, escalated = classify_wind(mph, 0)

    assert level is expected
    assert escalated is False


@pytest.mark.parametrize(
    ("in_hr", "expected"),
    [
        (0.099, LOW),
        (0.10, MODERATE),
        (0.25, HIGH),
        (0.50, SEVERE),
        (1.00, SEVERE),
        (1.01, NO_TRAVEL),
    ],
)
def test_rain_bands(in_hr: float, expected: RiskLevel) -> None:
    assert classify_rain(in_hr) is expected


@pytest.mark.parametrize(
    ("in_hr", "expected"),
    [
        (0.49, LOW),
        (0.5, MODERATE),
        (1.0, HIGH),
        (2.0, SEVERE),
        (3.0, SEVERE),
        (3.01, NO_TRAVEL),
    ],
)
def test_snow_bands(in_hr: float, expected: RiskLevel) -> None:
    assert classify_snow(in_hr) is expected


INVALID_VALUES = [math.nan, math.inf, -math.inf, -0.01]
INVALID_IDS = ["nan", "inf", "-inf", "negative"]


@pytest.mark.parametrize("bad", [None, *INVALID_VALUES], ids=["none", *INVALID_IDS])
def test_variable_classifiers_reject_missing_and_invalid_input(bad: float | None) -> None:
    assert classify_wind(bad, 80_000) == (None, False)
    assert classify_rain(bad) is None
    assert classify_snow(bad) is None


@pytest.mark.parametrize(
    ("mph", "load_lb", "expected", "escalated"),
    [
        (45, 30_000, SEVERE, False),
        (45, 30_001, NO_TRAVEL, True),
        (54.9, 30_000, SEVERE, False),
        (54.9, 30_001, NO_TRAVEL, True),
        (35, 40_000, HIGH, False),
        (35, 40_001, SEVERE, True),
        (44.9, 40_000, HIGH, False),
        (44.9, 40_001, SEVERE, True),
        (55, 0, NO_TRAVEL, False),
        (55, 30_000, NO_TRAVEL, False),
        (55, 80_000, NO_TRAVEL, False),
        (45, 40_001, NO_TRAVEL, True),
        (34.9, 80_000, MODERATE, False),
    ],
)
def test_wind_load_rules(mph: float, load_lb: int, expected: RiskLevel, escalated: bool) -> None:
    level, wind_escalated = classify_wind(mph, load_lb)
    assert level is expected
    assert wind_escalated is escalated

    result = classify(WeatherSample(wind_mph=mph, rain_in_hr=0, snow_in_hr=0), load_lb)
    assert result.level is expected
    assert result.load_escalated is escalated


def test_max_of_names_the_single_driver() -> None:
    result = classify(WeatherSample(wind_mph=20, rain_in_hr=0.30, snow_in_hr=0.6), 0)

    assert result.level is HIGH
    assert result.drivers == (Driver.RAIN,)
    assert (result.wind_level, result.rain_level, result.snow_level) == (LOW, HIGH, MODERATE)
    assert result.unknown_reason is None


def test_equal_levels_list_every_contributing_driver() -> None:
    result = classify(WeatherSample(wind_mph=36, rain_in_hr=0.30, snow_in_hr=1.5), 0)

    assert result.level is HIGH
    assert result.drivers == (Driver.WIND, Driver.RAIN, Driver.SNOW)


def test_load_escalation_counts_only_when_wind_drives_the_level() -> None:
    sample = WeatherSample(wind_mph=40, rain_in_hr=1.01, snow_in_hr=0)

    result = classify(sample, 42_000)

    assert result.wind_level is SEVERE
    assert result.level is NO_TRAVEL
    assert result.drivers == (Driver.RAIN,)
    assert result.load_escalated is False


@pytest.mark.parametrize(
    ("sample", "expected"),
    [
        (WeatherSample(wind_mph=47, rain_in_hr=1.5, snow_in_hr=0), NO_TRAVEL),
        (WeatherSample(wind_mph=40, rain_in_hr=0.6, snow_in_hr=0), SEVERE),
    ],
)
def test_escalated_wind_tied_with_rain_is_not_load_escalated(
    sample: WeatherSample, expected: RiskLevel
) -> None:
    # Rain alone already sets the level, so the load rule did not raise it.
    result = classify(sample, 42_000)

    assert result.level is expected
    assert result.drivers == (Driver.WIND, Driver.RAIN)
    assert result.load_escalated is False


def test_escalated_wind_alone_is_load_escalated() -> None:
    result = classify(WeatherSample(wind_mph=40, rain_in_hr=0.30, snow_in_hr=0), 42_000)

    assert result.level is SEVERE
    assert result.drivers == (Driver.WIND,)
    assert result.load_escalated is True


def test_partial_data_with_known_no_travel_is_no_travel() -> None:
    result = classify(WeatherSample(wind_mph=None, rain_in_hr=1.01, snow_in_hr=None), 0)

    assert result.level is NO_TRAVEL
    assert result.drivers == (Driver.RAIN,)
    assert result.wind_level is None
    assert result.unknown_reason is None


def test_partial_data_below_no_travel_is_unknown() -> None:
    result = classify(WeatherSample(wind_mph=None, rain_in_hr=0.50, snow_in_hr=0), 0)

    assert result.level is None
    assert result.unknown_reason == "forecast_unavailable"
    assert result.unknown_reason is UnknownReason.FORECAST_UNAVAILABLE
    assert result.drivers == ()
    # Known per-variable levels stay available for the checkpoint detail.
    assert (result.rain_level, result.snow_level) == (SEVERE, LOW)


def test_severe_wind_with_missing_rain_is_unknown() -> None:
    # Only a known No Travel survives missing data; Severe could still be outranked.
    result = classify(WeatherSample(wind_mph=50, rain_in_hr=None, snow_in_hr=0), 0)

    assert result.level is None
    assert result.unknown_reason is UnknownReason.FORECAST_UNAVAILABLE
    assert result.wind_level is SEVERE
    assert result.load_escalated is False


def test_all_missing_is_unknown() -> None:
    result = classify(WeatherSample(wind_mph=None, rain_in_hr=None, snow_in_hr=None), 80_000)

    assert result.level is None
    assert result.unknown_reason is UnknownReason.FORECAST_UNAVAILABLE


def test_risk_score_scale() -> None:
    # A-15: the enum value is the average-risk score, ordered LOW < ... < NO_TRAVEL.
    assert [int(level) for level in RiskLevel] == [0, 1, 2, 3, 4]
    assert sorted(RiskLevel) == [LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL]


def test_default_interval_is_selectable() -> None:
    assert DEFAULT_INTERVAL_MI in CHECKPOINT_INTERVALS_MI


@pytest.mark.parametrize("bad", INVALID_VALUES, ids=INVALID_IDS)
@pytest.mark.parametrize("field", ["wind_mph", "rain_in_hr", "snow_in_hr"])
def test_invalid_value_counts_as_missing(field: str, bad: float) -> None:
    # Any: the field name is chosen at run time, so mypy cannot match it to one parameter.
    change: dict[str, Any] = {field: bad}
    sample = replace(WeatherSample(wind_mph=10, rain_in_hr=0, snow_in_hr=0), **change)

    result = classify(sample, 0)

    assert result.level is None
    assert result.unknown_reason is UnknownReason.FORECAST_UNAVAILABLE
    level_field = field.split("_")[0] + "_level"
    assert getattr(result, level_field) is None


@pytest.mark.parametrize("bad", INVALID_VALUES, ids=INVALID_IDS)
def test_invalid_value_does_not_hide_known_no_travel(bad: float) -> None:
    result = classify(WeatherSample(wind_mph=bad, rain_in_hr=0, snow_in_hr=3.01), 0)

    assert result.level is NO_TRAVEL
    assert result.drivers == (Driver.SNOW,)


def test_unknown_factory_beyond_forecast_range() -> None:
    result = Classification.unknown(UnknownReason.BEYOND_FORECAST_RANGE)

    assert result == Classification(
        level=None,
        wind_level=None,
        rain_level=None,
        snow_level=None,
        drivers=(),
        load_escalated=False,
        wind_load_escalated=False,
        unknown_reason=UnknownReason.BEYOND_FORECAST_RANGE,
    )
    assert result.unknown_reason == "beyond_forecast_range"


def test_partial_data_with_load_escalated_wind_at_no_travel() -> None:
    result = classify(WeatherSample(wind_mph=47, rain_in_hr=None, snow_in_hr=0), 42_000)

    assert result.level is NO_TRAVEL
    assert result.drivers == (Driver.WIND,)
    assert result.load_escalated is True
    assert result.rain_level is None


def test_partial_data_with_only_snow_at_no_travel() -> None:
    result = classify(WeatherSample(wind_mph=None, rain_in_hr=None, snow_in_hr=3.01), 0)

    assert result.level is NO_TRAVEL
    assert result.drivers == (Driver.SNOW,)
    assert result.load_escalated is False
    assert result.unknown_reason is None


def test_wind_load_escalation_is_kept_when_rain_drives_the_level() -> None:
    result = classify(WeatherSample(wind_mph=40, rain_in_hr=1.01, snow_in_hr=0), 42_000)

    assert result.load_escalated is False
    assert result.wind_load_escalated is True


def test_wind_load_escalation_is_kept_when_the_result_is_unknown() -> None:
    result = classify(WeatherSample(wind_mph=40, rain_in_hr=None, snow_in_hr=0), 42_000)

    assert result.level is None
    assert result.wind_level is SEVERE
    assert result.load_escalated is False
    assert result.wind_load_escalated is True


def test_unescalated_wind_is_not_marked() -> None:
    result = classify(WeatherSample(wind_mph=40, rain_in_hr=None, snow_in_hr=0), 40_000)

    assert result.wind_level is HIGH
    assert result.wind_load_escalated is False


@pytest.mark.parametrize(
    ("level", "reason"),
    [(None, None), (LOW, UnknownReason.FORECAST_UNAVAILABLE)],
    ids=["unknown-without-reason", "known-with-reason"],
)
def test_classification_rejects_level_and_reason_mismatch(
    level: RiskLevel | None, reason: UnknownReason | None
) -> None:
    with pytest.raises(ValueError, match="UNKNOWN classification needs a reason"):
        Classification(
            level=level,
            wind_level=None,
            rain_level=None,
            snow_level=None,
            drivers=(),
            load_escalated=False,
            wind_load_escalated=False,
            unknown_reason=reason,
        )


@pytest.mark.parametrize(
    ("sample", "load_lb", "level", "load_escalated"),
    [
        # Wind 60 from one slot end, the other end missing: already No Travel.
        (WeatherSample(60, 0, 0, wind_is_lower_bound=True), 0, NO_TRAVEL, False),
        # Rain 1.5 with showers missing: already No Travel.
        (WeatherSample(10, 1.5, 0, rain_is_lower_bound=True), 0, NO_TRAVEL, False),
        # 47 mph at 42,000 lb reaches No Travel through the load rule.
        (WeatherSample(47, 0, 0, wind_is_lower_bound=True), 42_000, NO_TRAVEL, True),
        # 40 mph at 42,000 lb is only Severe: the missing part could be worse.
        (WeatherSample(40, 0, 0, wind_is_lower_bound=True), 42_000, None, False),
        (WeatherSample(10, 0.6, 0, rain_is_lower_bound=True), 0, None, False),
    ],
)
def test_a_lower_bound_counts_only_when_it_reaches_no_travel(
    sample: WeatherSample, load_lb: int, level: RiskLevel | None, load_escalated: bool
) -> None:
    result = classify(sample, load_lb)
    assert result.level is level
    assert result.load_escalated is load_escalated
    if level is None:
        assert result.unknown_reason is UnknownReason.FORECAST_UNAVAILABLE
        assert result.wind_load_escalated is False
