"""Risk levels and the result of classifying one weather sample (rule.md section 7)."""

from dataclasses import dataclass
from enum import IntEnum, StrEnum
from typing import Self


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
    # True only when a load rule raised the checkpoint's overall level (FR-10).
    load_escalated: bool
    unknown_reason: UnknownReason | None

    @classmethod
    def unknown(
        cls,
        reason: UnknownReason,
        wind_level: RiskLevel | None = None,
        rain_level: RiskLevel | None = None,
        snow_level: RiskLevel | None = None,
    ) -> Self:
        """An UNKNOWN checkpoint, keeping any per-variable levels that are known."""
        return cls(
            level=None,
            wind_level=wind_level,
            rain_level=rain_level,
            snow_level=snow_level,
            drivers=(),
            load_escalated=False,
            unknown_reason=reason,
        )
