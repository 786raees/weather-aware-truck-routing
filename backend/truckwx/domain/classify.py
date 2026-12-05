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
    """Forecast values at a checkpoint's ETA; `None` means the value is missing."""

    wind_mph: float | None
    rain_in_hr: float | None
    snow_in_hr: float | None


def _usable(value: float | None) -> float | None:
    # NaN, infinities and negative rates or speeds are physically invalid: treat them as missing.
    return value if value is not None and math.isfinite(value) and value >= 0 else None


def _band(value: float, floors: tuple[float, ...]) -> RiskLevel:
    # The number of band floors at or below the value is the level (lower bound inclusive).
    return RiskLevel(bisect_right(floors, value))


def classify_wind(mph: float, load_lb: int) -> tuple[RiskLevel, bool]:
    """Wind level after the load rules, and whether a load rule raised it."""
    level = _band(mph, _WIND_FLOORS)
    if level is RiskLevel.SEVERE and load_lb > LOAD_NO_TRAVEL_ABOVE_LB:
        return RiskLevel.NO_TRAVEL, True
    if level is RiskLevel.HIGH and load_lb > LOAD_SEVERE_ABOVE_LB:
        return RiskLevel.SEVERE, True
    return level, False


def classify_rain(in_hr: float) -> RiskLevel:
    if in_hr > RAIN_NO_TRAVEL_ABOVE_IN_HR:
        return RiskLevel.NO_TRAVEL
    return _band(in_hr, _RAIN_FLOORS)


def classify_snow(in_hr: float) -> RiskLevel:
    if in_hr > SNOW_NO_TRAVEL_ABOVE_IN_HR:
        return RiskLevel.NO_TRAVEL
    return _band(in_hr, _SNOW_FLOORS)


def classify(sample: WeatherSample, load_lb: int) -> Classification:
    """Max of wind (after load rules), rain and snow, with the partial-data rule (FR-11).

    A missing, non-finite or negative value counts as missing.
    """
    wind_mph = _usable(sample.wind_mph)
    rain_in_hr = _usable(sample.rain_in_hr)
    snow_in_hr = _usable(sample.snow_in_hr)
    wind: RiskLevel | None = None
    wind_escalated = False
    if wind_mph is not None:
        wind, wind_escalated = classify_wind(wind_mph, load_lb)
    rain = None if rain_in_hr is None else classify_rain(rain_in_hr)
    snow = None if snow_in_hr is None else classify_snow(snow_in_hr)

    known = {
        driver: level
        for driver, level in ((Driver.WIND, wind), (Driver.RAIN, rain), (Driver.SNOW, snow))
        if level is not None
    }
    # A missing value could be worse than anything known, unless the known ones are No Travel.
    if len(known) < len(Driver) and RiskLevel.NO_TRAVEL not in known.values():
        return Classification(
            level=None,
            wind_level=wind,
            rain_level=rain,
            snow_level=snow,
            drivers=(),
            load_escalated=False,
            unknown_reason=UnknownReason.FORECAST_UNAVAILABLE,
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
        unknown_reason=None,
    )
