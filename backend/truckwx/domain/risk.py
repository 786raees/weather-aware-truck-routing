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
    # True when a load rule raised the wind level, even if wind is not the driver or the
    # result is UNKNOWN, so a detail view can explain the wind level.
    wind_load_escalated: bool
    unknown_reason: UnknownReason | None

    def __post_init__(self) -> None:
        if (self.level is None) != (self.unknown_reason is not None):
            raise ValueError("an UNKNOWN classification needs a reason, and only it may have one")

    @classmethod
    def unknown(
        cls,
        reason: UnknownReason,
        wind_level: RiskLevel | None = None,
        rain_level: RiskLevel | None = None,
        snow_level: RiskLevel | None = None,
        wind_load_escalated: bool = False,
    ) -> Self:
        """An UNKNOWN checkpoint, keeping any per-variable levels that are known."""
        return cls(
            level=None,
            wind_level=wind_level,
            rain_level=rain_level,
            snow_level=snow_level,
            drivers=(),
            load_escalated=False,
            wind_load_escalated=wind_load_escalated,
            unknown_reason=reason,
        )
