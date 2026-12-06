"""Classify a weather sample into a risk level exactly per rule.md section 7."""

import math
from bisect import bisect_right
from dataclasses import dataclass

from truckwx.domain.risk import Classification, Driver, RiskLevel, UnknownReason
from truckwx.domain.thresholds import (
    LOAD_NO_TRAVEL_ABOVE_LB,
    LOAD_SEVERE_ABOVE_LB,
    RAIN_HIGH_IN_HR,
    RAIN_MODERATE_IN_HR,
    RAIN_NO_TRAVEL_ABOVE_IN_HR,
    RAIN_SEVERE_IN_HR,
    SNOW_HIGH_IN_HR,
    SNOW_MODERATE_IN_HR,
    SNOW_NO_TRAVEL_ABOVE_IN_HR,
    SNOW_SEVERE_IN_HR,
    WIND_HIGH_MPH,
    WIND_MODERATE_MPH,
    WIND_NO_TRAVEL_MPH,
    WIND_SEVERE_MPH,
)

# Inclusive lower bounds of MODERATE, HIGH, SEVERE (and NO_TRAVEL for wind), ascending.
_WIND_FLOORS = (WIND_MODERATE_MPH, WIND_HIGH_MPH, WIND_SEVERE_MPH, WIND_NO_TRAVEL_MPH)
_RAIN_FLOORS = (RAIN_MODERATE_IN_HR, RAIN_HIGH_IN_HR, RAIN_SEVERE_IN_HR)
_SNOW_FLOORS = (SNOW_MODERATE_IN_HR, SNOW_HIGH_IN_HR, SNOW_SEVERE_IN_HR)


@dataclass(frozen=True, slots=True)
class WeatherSample:
    """Forecast values at a checkpoint's ETA; `None` means the value is missing.

    A lower-bound value was combined from only the valid parts of a forecast slot: the true
    value is at least this high, so it counts as known only when it alone gives No Travel.
    """

    wind_mph: float | None
    rain_in_hr: float | None
    snow_in_hr: float | None
    wind_is_lower_bound: bool = False
    rain_is_lower_bound: bool = False


def _usable(value: float | None) -> float | None:
    # NaN, infinities and negative rates or speeds are physically invalid: treat them as missing.
    return value if value is not None and math.isfinite(value) and value >= 0 else None


# Indexed by level value: a tuple lookup instead of an enum call, since the heatmap calls each
# classifier about 12,000 times a request.
_LEVELS = tuple(RiskLevel)


def _band(value: float, floors: tuple[float, ...]) -> RiskLevel:
    # The number of band floors at or below the value is the level (lower bound inclusive).
    return _LEVELS[bisect_right(floors, value)]


def classify_wind(mph: float | None, load_lb: int) -> tuple[RiskLevel | None, bool]:
    """Wind level after the load rules, and whether a load rule raised it.

    Missing or invalid wind gives `(None, False)`.
    """
    value = _usable(mph)
    if value is None:
        return None, False
    level = _band(value, _WIND_FLOORS)
    if level is RiskLevel.SEVERE and load_lb > LOAD_NO_TRAVEL_ABOVE_LB:
        return RiskLevel.NO_TRAVEL, True
    if level is RiskLevel.HIGH and load_lb > LOAD_SEVERE_ABOVE_LB:
        return RiskLevel.SEVERE, True
    return level, False


def classify_rain(in_hr: float | None) -> RiskLevel | None:
    """Rain level, or None when the value is missing or invalid."""
    value = _usable(in_hr)
    if value is None:
        return None
    if value > RAIN_NO_TRAVEL_ABOVE_IN_HR:
        return RiskLevel.NO_TRAVEL
    return _band(value, _RAIN_FLOORS)


def classify_snow(in_hr: float | None) -> RiskLevel | None:
    """Snow level, or None when the value is missing or invalid."""
    value = _usable(in_hr)
    if value is None:
        return None
    if value > SNOW_NO_TRAVEL_ABOVE_IN_HR:
        return RiskLevel.NO_TRAVEL
    return _band(value, _SNOW_FLOORS)


def classify(sample: WeatherSample, load_lb: int) -> Classification:
    """Max of wind (after load rules), rain and snow, with the partial-data rule (FR-11).

    A missing, non-finite or negative value counts as missing.
    """
    wind, wind_escalated = classify_wind(sample.wind_mph, load_lb)
    # Below No Travel a lower bound proves nothing (the missing part could be worse).
    if sample.wind_is_lower_bound and wind is not RiskLevel.NO_TRAVEL:
        wind, wind_escalated = None, False
    rain = classify_rain(sample.rain_in_hr)
    if sample.rain_is_lower_bound and rain is not RiskLevel.NO_TRAVEL:
        rain = None
    snow = classify_snow(sample.snow_in_hr)

    known = {
        driver: level
        for driver, level in ((Driver.WIND, wind), (Driver.RAIN, rain), (Driver.SNOW, snow))
        if level is not None
    }
    # A missing value could be worse than anything known, unless the known ones are No Travel.
    if len(known) < len(Driver) and RiskLevel.NO_TRAVEL not in known.values():
        return Classification.unknown(
            UnknownReason.FORECAST_UNAVAILABLE, wind, rain, snow, wind_escalated
        )

    level = max(known.values())
    drivers = tuple(driver for driver, value in known.items() if value is level)
    return Classification(
        level=level,
        wind_level=wind,
        rain_level=rain,
        snow_level=snow,
        drivers=drivers,
        # A load rule raises wind by exactly one level, so it raised the checkpoint's level
        # only when the escalated wind alone sets it; a tie means the level was already there.
        load_escalated=wind_escalated and drivers == (Driver.WIND,),
        wind_load_escalated=wind_escalated,
        unknown_reason=None,
    )
