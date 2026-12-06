"""Pick the forecast values for the hour a truck is in (FR-09, ADR-08).

Open-Meteo stamps precipitation, snowfall and gusts at `T` as the total (or max) over the
hour ending at `T`, while wind speed at `T` is the instant. For the slot `[H, H+1)` that
contains an ETA:

- rain = rain[H+1] + showers[H+1] (liquid only, A-02);
- snow = snowfall[H+1];
- wind = max(wind[H], wind[H+1]), the conservative value over the slot;
- gust = gust[H+1] (display only, A-01).
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from truckwx.domain.classify import WeatherSample
from truckwx.domain.eta import require_aware
from truckwx.domain.risk import UnknownReason
from truckwx.domain.units import SECONDS_PER_HOUR


def floor_hour_utc(t: datetime) -> datetime:
    """Start of the UTC hour containing an aware `t`.

    Every US zone is a whole-hour offset from UTC, so this is also the local hour.
    """
    require_aware(t)
    return t.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


@dataclass(frozen=True, slots=True, eq=False)
class HourlySeries:
    """One point's hourly forecast: index `h` is `start_epoch + h` hours (UTC).

    The arrays are parallel; a missing value is NaN, which classification treats as missing.
    """

    start_epoch: int
    wind_mph: Sequence[float]
    gust_mph: Sequence[float]
    rain_in_hr: Sequence[float]
    showers_in_hr: Sequence[float]
    snowfall_in_hr: Sequence[float]

    def __post_init__(self) -> None:
        if self.start_epoch % SECONDS_PER_HOUR:
            raise ValueError("a series starts on a whole UTC hour")
        lengths = {
            len(values)
            for values in (
                self.wind_mph,
                self.gust_mph,
                self.rain_in_hr,
                self.showers_in_hr,
                self.snowfall_in_hr,
            )
        }
        if len(lengths) != 1:
            raise ValueError("every variable needs one value per hour")


@dataclass(frozen=True, slots=True)
class SlotWeather:
    """Forecast for the slot `[slot_start, slot_start + 1 h)`; NaN means missing.

    A combined value with an invalid part is built from its valid parts and flagged as a
    lower bound (see `WeatherSample`).
    """

    slot_start: datetime
    wind_mph: float
    gust_mph: float
    rain_in_hr: float
    snow_in_hr: float
    wind_is_lower_bound: bool = False
    rain_is_lower_bound: bool = False

    def sample(self) -> WeatherSample:
        return WeatherSample(
            self.wind_mph,
            self.rain_in_hr,
            self.snow_in_hr,
            wind_is_lower_bound=self.wind_is_lower_bound,
            rain_is_lower_bound=self.rain_is_lower_bound,
        )


def _valid_parts(*values: float) -> list[float]:
    # max() and + would let an invalid part through (max(nan, 5) even depends on order).
    return [v for v in values if math.isfinite(v) and v >= 0]


def slot_weather(series: HourlySeries, t: datetime) -> SlotWeather | UnknownReason:
    """Weather for the forecast hour containing `t`, or why it is UNKNOWN.

    Both slot ends must be in the series; otherwise the result is `beyond_forecast_range`.
    """
    return hour_weather(series, floor_hour_utc(t))


def hour_weather(series: HourlySeries, start: datetime) -> SlotWeather | UnknownReason:
    """`slot_weather` for the slot starting at `start`, a whole UTC hour.

    For callers that read the same slots for many series (the heatmap): the slot is found
    once, not once per series.
    """
    epoch = start.timestamp()
    if epoch % SECONDS_PER_HOUR:
        raise ValueError(f"a slot starts on a whole hour, got {start.isoformat()}")
    h = (int(epoch) - series.start_epoch) // SECONDS_PER_HOUR
    end = h + 1
    if h < 0 or end >= len(series.wind_mph):
        return UnknownReason.BEYOND_FORECAST_RANGE
    wind = _valid_parts(series.wind_mph[h], series.wind_mph[end])
    rain = _valid_parts(series.rain_in_hr[end], series.showers_in_hr[end])
    return SlotWeather(
        slot_start=start,
        wind_mph=max(wind) if wind else math.nan,
        gust_mph=series.gust_mph[end],
        rain_in_hr=sum(rain) if rain else math.nan,
        snow_in_hr=series.snowfall_in_hr[end],
        wind_is_lower_bound=len(wind) < 2,
        rain_is_lower_bound=len(rain) < 2,
    )
