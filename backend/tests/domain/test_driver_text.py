"""Shown forecast values and the driver text of one checkpoint (FR-10, FR-11)."""

import math
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from truckwx.domain.classify import WeatherSample, classify, classify_rain, classify_wind
from truckwx.domain.explain import (
    NO_WEATHER,
    ShownWeather,
    driver_text,
    shown_value,
    shown_weather,
)
from truckwx.domain.forecast import SlotWeather
from truckwx.domain.risk import Classification, RiskLevel, UnknownReason
from truckwx.domain.thresholds import (
    LOAD_NO_TRAVEL_ABOVE_LB,
    PRECIP_DECIMALS,
    RAIN_NO_TRAVEL_ABOVE_IN_HR,
    WIND_DECIMALS,
    WIND_NO_TRAVEL_MPH,
)

SLOT = datetime(2026, 12, 8, 17, tzinfo=UTC)
HEAVY = 42_000
LIGHT = 20_000


def slot(
    wind: float = 10.0, rain: float = 0.0, snow: float = 0.0, gust: float = 20.0
) -> SlotWeather:
    return SlotWeather(SLOT, wind, gust, rain, snow)


def shown(weather: SlotWeather, load: int = LIGHT) -> ShownWeather:
    return shown_weather(weather, classify(weather.sample(), load), load)


def text(wind: float = 10.0, rain: float = 0.0, snow: float = 0.0, load: int = LIGHT) -> str:
    weather = slot(wind, rain, snow)
    return driver_text(classify(weather.sample(), load), shown(weather, load), load)


def test_wind_with_a_heavy_load_names_the_load_rule() -> None:
    assert (
        text(wind=47.2, load=HEAVY) == "Wind 47.2 mph with 42,000 lb load → No Travel (load rule)"
    )
    assert text(wind=47.2, load=LIGHT) == "Wind 47.2 mph → Severe"


def test_several_drivers_are_listed_in_variable_order() -> None:
    assert text(wind=0.0, rain=0.0, snow=0.0) == "Wind 0 mph, rain 0 in/hr and snow 0 in/hr → Low"
    assert text(wind=40.0, snow=1.5) == "Wind 40 mph and snow 1.5 in/hr → High"


def test_a_load_rule_that_ties_another_driver_is_named_without_claiming_the_level() -> None:
    # Wind 40 mph is High; the heavy load raises it to Severe, which the snow already set.
    assert text(wind=40.0, snow=2.5, load=HEAVY) == (
        "Wind 40 mph with 42,000 lb load and snow 2.5 in/hr → Severe"
    )


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        (UnknownReason.FORECAST_UNAVAILABLE, "Forecast unavailable"),
        (UnknownReason.BEYOND_FORECAST_RANGE, "Beyond forecast range"),
    ],
)
def test_an_unknown_checkpoint_gives_its_reason(reason: UnknownReason, expected: str) -> None:
    assert driver_text(Classification.unknown(reason), NO_WEATHER, LIGHT) == expected


def test_partial_data_no_travel_names_only_the_known_driver() -> None:
    risk = classify(WeatherSample(60.0, None, None), LIGHT)
    weather = ShownWeather(60.0, None, None, None)
    assert driver_text(risk, weather, LIGHT) == "Wind 60 mph → No Travel"


def wind_level(load: int) -> Callable[[float], RiskLevel | None]:
    return lambda mph: classify_wind(mph, load)[0]


@pytest.mark.parametrize(
    ("mph", "load", "shown"),
    [
        (47.24, LIGHT, 47.2),
        (47.25, LIGHT, 47.3),  # a half rounds up
        (54.96, LIGHT, 54.9),  # Severe: never 55.0, the first No Travel value
        (WIND_NO_TRAVEL_MPH, LIGHT, WIND_NO_TRAVEL_MPH),
        (44.96, LOAD_NO_TRAVEL_ABOVE_LB, 44.9),  # High with that load, not 45.0 (Severe)
    ],
)
def test_wind_never_shows_a_number_of_another_band(mph: float, load: int, shown: float) -> None:
    assert shown_value(mph, WIND_DECIMALS, wind_level(load)) == shown


def test_rain_just_above_the_strict_no_travel_bound_rounds_up() -> None:
    rain = RAIN_NO_TRAVEL_ABOVE_IN_HR + 0.004
    assert classify_rain(rain) is not classify_rain(RAIN_NO_TRAVEL_ABOVE_IN_HR)
    shown = shown_value(rain, PRECIP_DECIMALS, classify_rain)
    assert shown == 1.01
    assert text(rain=rain) == "Rain 1.01 in/hr → No Travel"


def test_missing_values_are_shown_as_none() -> None:
    weather = shown(slot(wind=math.nan, rain=math.nan, snow=math.nan, gust=math.nan))
    assert weather == NO_WEATHER


@pytest.mark.parametrize("bad", [-0.5, math.inf])
def test_an_invalid_value_is_not_shown_beside_an_unknown_level(bad: float) -> None:
    weather = slot(wind=30.0, rain=bad, gust=bad)
    risk = classify(weather.sample(), LIGHT)
    assert risk.level is None
    assert shown(weather) == ShownWeather(30.0, None, None, 0.0)


def test_a_wind_lower_bound_is_shown_only_when_it_gives_no_travel() -> None:
    below = replace(slot(wind=30.0), wind_is_lower_bound=True)
    assert classify(below.sample(), LIGHT).wind_level is None
    assert shown(below).wind_mph is None
    gale = replace(slot(wind=60.0), wind_is_lower_bound=True)
    assert shown(gale).wind_mph == 60.0
    assert driver_text(classify(gale.sample(), LIGHT), shown(gale), LIGHT) == (
        "Wind 60 mph → No Travel"
    )


def test_gusts_round_half_up_with_no_band() -> None:
    assert shown(slot(gust=61.25)).gust_mph == 61.3
