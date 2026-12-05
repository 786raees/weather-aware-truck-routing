"""Risk levels and the result of classifying one weather sample (rule.md section 7)."""

from dataclasses import dataclass
from enum import IntEnum, StrEnum


class RiskLevel(IntEnum):
    """Ordered risk levels. The int value is the average-risk score (A-15)."""

    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4


class Driver(StrEnum):
    """A weather variable that can set a checkpoint's risk level."""

    WIND = "wind"
    RAIN = "rain"
    SNOW = "snow"


class UnknownReason(StrEnum):
    """Why a checkpoint has no risk level (FR-11)."""

    FORECAST_UNAVAILABLE = "forecast_unavailable"
    BEYOND_FORECAST_RANGE = "beyond_forecast_range"


@dataclass(frozen=True, slots=True)
class Classification:
    """Risk of one checkpoint. `level is None` means UNKNOWN, kept out of max() and averages."""

    level: RiskLevel | None
    wind_level: RiskLevel | None
    rain_level: RiskLevel | None
    snow_level: RiskLevel | None
    # Variables whose level equals `level`; empty when UNKNOWN.
    drivers: tuple[Driver, ...]
    # True when a load rule raised the wind level and wind is one of the drivers.
    load_escalated: bool
    unknown_reason: UnknownReason | None
