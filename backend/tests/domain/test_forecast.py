import math
from array import array
from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from tests.domain.routes import straight_route
from truckwx.domain.classify import WeatherSample, classify
from truckwx.domain.eta import eta_at
from truckwx.domain.forecast import (
    HourlySeries,
    SlotWeather,
    floor_hour_utc,
    hour_weather,
    slot_weather,
)
from truckwx.domain.risk import RiskLevel, UnknownReason
from truckwx.domain.sampling import sample_route
from truckwx.domain.thresholds import DEFAULT_INTERVAL_MI
from truckwx.domain.units import SECONDS_PER_HOUR

SERIES_START = datetime(2026, 12, 7, 0, 0, tzinfo=UTC)
HOURS = 48


def series(**overrides: dict[int, float]) -> HourlySeries:
    """48 hours from SERIES_START where each variable's value encodes its hour index."""
    values = {
        "wind_mph": [10.0 + h for h in range(HOURS)],
        "gust_mph": [30.0 + h for h in range(HOURS)],
        "rain_in_hr": [h / 100 for h in range(HOURS)],
        "showers_in_hr": [h / 1000 for h in range(HOURS)],
        "snowfall_in_hr": [h / 10 for h in range(HOURS)],
    }
    for name, by_hour in overrides.items():
        for hour, value in by_hour.items():
            values[name][hour] = value
    return HourlySeries(int(SERIES_START.timestamp()), **values)


def at(hour: int, minute: int = 0) -> datetime:
    return SERIES_START + timedelta(hours=hour, minutes=minute)


def test_eta_1420_uses_the_1400_to_1500_slot() -> None:
    # Wind falls from 14:00 to 15:00, so the slot's conservative wind is the 14:00 value.
    result = slot_weather(series(wind_mph={14: 40.0, 15: 30.0}), at(14, 20))
    assert result == SlotWeather(
        slot_start=at(14),
        wind_mph=40.0,
        gust_mph=30.0 + 15,
        rain_in_hr=15 / 100 + 15 / 1000,
        snow_in_hr=15 / 10,
    )


def test_a_sampled_checkpoint_at_1420_uses_the_1400_slot() -> None:
    # 60 mph: the 25-mile checkpoint is reached 25 min after a 13:55 departure, at 14:20.
    coords, cum_s = straight_route(100.0, vertices=5)
    route = sample_route(coords, cum_s, 100.0, cum_s[-1], DEFAULT_INTERVAL_MI, at(13, 55))
    checkpoint = route.checkpoints[1]
    assert checkpoint.eta == at(14, 20)
    forecast = series(wind_mph={14: 40.0, 15: 30.0})
    assert slot_weather(forecast, checkpoint.eta) == slot_weather(forecast, at(14, 20))
    result = slot_weather(forecast, checkpoint.eta)
    assert isinstance(result, SlotWeather)
    assert (result.slot_start, result.wind_mph, result.snow_in_hr) == (at(14), 40.0, 15 / 10)


def test_slot_wind_is_the_later_instant_when_wind_rises() -> None:
    result = slot_weather(series(), at(14, 20))
    assert isinstance(result, SlotWeather)
    assert result.wind_mph == 10.0 + 15


def test_an_eta_on_the_hour_starts_that_slot() -> None:
    result = slot_weather(series(), at(15))
    assert isinstance(result, SlotWeather)
    assert result.slot_start == at(15)


@pytest.mark.parametrize("minute", [0, 20, 59])
def test_hour_weather_is_the_slot_of_any_instant_in_that_hour(minute: int) -> None:
    assert hour_weather(series(), at(14)) == slot_weather(series(), at(14, minute))


def test_hour_weather_needs_a_whole_hour() -> None:
    with pytest.raises(ValueError, match="whole hour"):
        hour_weather(series(), at(14, 20))


def test_the_slot_is_the_same_hour_in_any_offset() -> None:
    central = timezone(timedelta(hours=-6))
    eta = datetime(2026, 12, 7, 8, 20, tzinfo=central)  # 14:20 UTC
    assert floor_hour_utc(eta) == at(14)
    assert slot_weather(series(), eta) == slot_weather(series(), at(14, 20))


def test_departure_three_hours_later_moves_every_slot_three_hours() -> None:
    coords, cum_s = straight_route(612.0, vertices=200)
    departure = at(2, 40)
    early = sample_route(coords, cum_s, 612.0, cum_s[-1], DEFAULT_INTERVAL_MI, departure)
    late = sample_route(
        coords, cum_s, 612.0, cum_s[-1], DEFAULT_INTERVAL_MI, departure + timedelta(hours=3)
    )
    forecast = series()
    for a, b in zip(early.checkpoints, late.checkpoints, strict=True):
        slot_a, slot_b = slot_weather(forecast, a.eta), slot_weather(forecast, b.eta)
        assert isinstance(slot_a, SlotWeather)
        assert isinstance(slot_b, SlotWeather)
        assert slot_b.slot_start - slot_a.slot_start == timedelta(hours=3)


@pytest.mark.parametrize(
    "eta",
    [
        at(HOURS - 1, 10),  # slot end (hour 48) lies past the series
        at(HOURS + 30),
        at(0) - timedelta(minutes=1),  # slot start (23:00 the day before) is before the series
    ],
)
def test_an_eta_outside_the_series_is_beyond_forecast_range(eta: datetime) -> None:
    assert slot_weather(series(), eta) is UnknownReason.BEYOND_FORECAST_RANGE


def test_the_first_and_last_complete_slots_are_in_range() -> None:
    assert isinstance(slot_weather(series(), at(0)), SlotWeather)
    assert isinstance(slot_weather(series(), at(HOURS - 2, 59)), SlotWeather)


@pytest.mark.parametrize(
    ("overrides", "load_lb", "level"),
    [
        # One valid end of the hour already at No Travel decides the wind, in either order.
        ({"wind_mph": {14: 60.0, 15: math.nan}}, 0, RiskLevel.NO_TRAVEL),
        ({"wind_mph": {14: math.nan, 15: 60.0}}, 0, RiskLevel.NO_TRAVEL),
        ({"rain_in_hr": {15: 1.5}, "showers_in_hr": {15: math.nan}}, 0, RiskLevel.NO_TRAVEL),
        ({"wind_mph": {14: 47.0, 15: -1.0}}, 42_000, RiskLevel.NO_TRAVEL),
        # Below No Travel the missing part could be worse, so the checkpoint is UNKNOWN.
        ({"wind_mph": {14: 40.0, 15: math.nan}}, 42_000, None),
        # A negative part must not shrink the sum into a valid-looking rate.
        ({"showers_in_hr": {15: -0.2}}, 0, None),
        ({"wind_mph": {14: math.nan, 15: math.nan}}, 0, None),
    ],
)
def test_an_invalid_part_leaves_a_lower_bound(
    overrides: dict[str, dict[int, float]], load_lb: int, level: RiskLevel | None
) -> None:
    result = slot_weather(series(**overrides), at(14, 20))
    assert isinstance(result, SlotWeather)
    assert result.wind_is_lower_bound is ("wind_mph" in overrides)
    assert result.rain_is_lower_bound is (
        "rain_in_hr" in overrides or "showers_in_hr" in overrides
    )
    assert classify(result.sample(), load_lb).level is level


def test_a_lower_bound_is_the_valid_parts() -> None:
    wind_only = slot_weather(series(wind_mph={15: math.nan}), at(14, 20))
    rain_only = slot_weather(series(rain_in_hr={15: math.inf}), at(14, 20))
    no_wind = slot_weather(series(wind_mph={14: math.nan, 15: -1.0}), at(14, 20))
    assert isinstance(wind_only, SlotWeather)
    assert isinstance(rain_only, SlotWeather)
    assert isinstance(no_wind, SlotWeather)
    assert wind_only.wind_mph == 10.0 + 14
    assert rain_only.rain_in_hr == 15 / 1000
    assert math.isnan(no_wind.wind_mph)


def test_slot_sample_feeds_the_classifier() -> None:
    result = slot_weather(series(), at(14, 20))
    assert isinstance(result, SlotWeather)
    sample = result.sample()
    assert sample == WeatherSample(result.wind_mph, result.rain_in_hr, result.snow_in_hr)


def test_float32_arrays_are_accepted() -> None:
    values = array("f", [12.5] * HOURS)
    forecast = HourlySeries(int(SERIES_START.timestamp()), values, values, values, values, values)
    result = slot_weather(forecast, at(3, 30))
    assert isinstance(result, SlotWeather)
    assert result.rain_in_hr == 25.0


def test_series_must_start_on_the_hour() -> None:
    with pytest.raises(ValueError, match="whole UTC hour"):
        HourlySeries(int(SERIES_START.timestamp()) + 60, [1.0], [1.0], [1.0], [1.0], [1.0])


def test_series_variables_must_be_parallel() -> None:
    with pytest.raises(ValueError, match="one value per hour"):
        HourlySeries(int(SERIES_START.timestamp()), [1.0, 2.0], [1.0], [1.0], [1.0], [1.0])


def test_naive_datetimes_are_rejected() -> None:
    with pytest.raises(ValueError, match="naive"):
        floor_hour_utc(datetime(2026, 12, 7, 14, 20))
    with pytest.raises(ValueError, match="naive"):
        slot_weather(series(), datetime(2026, 12, 7, 14, 20))


@pytest.mark.parametrize(
    ("departure", "slot_utc"),
    [
        # 23:00 CST + 6 h across spring forward is 11:00 UTC (06:00 CDT).
        (datetime(2026, 3, 7, 23, 0, tzinfo=ZoneInfo("America/Chicago")), 11),
        (datetime(2026, 3, 7, 23, 0, tzinfo=ZoneInfo("America/Denver")), 12),
    ],
)
def test_slot_across_dst_follows_the_utc_instant(departure: datetime, slot_utc: int) -> None:
    start = datetime(2026, 3, 8, 0, 0, tzinfo=UTC)
    hourly = [float(h) for h in range(24)]
    forecast = HourlySeries(int(start.timestamp()), hourly, hourly, hourly, hourly, hourly)
    result = slot_weather(forecast, eta_at(departure, 6 * SECONDS_PER_HOUR))
    assert isinstance(result, SlotWeather)
    assert result.slot_start == start + timedelta(hours=slot_utc)
    assert result.snow_in_hr == slot_utc + 1
