"""Open-Meteo hourly forecasts for up to 100 points per call (ARCHITECTURE §2.3, ADR-03).

Units are requested as mph and inches, so the conversion factor is 1; the response's
`hourly_units` is checked so a silent unit change can never reach classification.
"""

import argparse
import math
import os
from array import array
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Final

from django.conf import settings

from truckwx.clients import http
from truckwx.clients.errors import UpstreamBadResponse
from truckwx.domain.forecast import HourlySeries
from truckwx.domain.units import SECONDS_PER_HOUR
from truckwx.services.deadline import Deadline

UPSTREAM: Final = "weather"
PAID_BASE_URL: Final = "https://customer-api.open-meteo.com"
MAX_POINTS_PER_CALL: Final = 100
FORECAST_DAYS: Final = 8
# Response field -> accepted `hourly_units` labels. Open-Meteo labels mph "mp/h" (checked
# against a live response on 2026-12-06).
HOURLY_UNITS: Final = {
    "wind_speed_10m": {"mph", "mp/h"},
    "wind_gusts_10m": {"mph", "mp/h"},
    "rain": {"inch"},
    "showers": {"inch"},
    "snowfall": {"inch"},
}
PARAMS: Final = {
    "hourly": ",".join(HOURLY_UNITS),
    "wind_speed_unit": "mph",
    "precipitation_unit": "inch",
    "timeformat": "unixtime",
    "timezone": "GMT",
    "forecast_days": str(FORECAST_DAYS),
}

_client = http.make_client()


def _base_url() -> str:
    # shortcut: a key always uses the paid host, so OPEN_METEO_BASE_URL only applies without
    # a key; give the key its own base-URL setting if a proxy is ever needed in front of it.
    return PAID_BASE_URL if settings.OPEN_METEO_API_KEY else settings.OPEN_METEO_BASE_URL


FLOAT32_MAX: Final = (2 - 2**-23) * 2**127  # largest value a float32 series can hold


def _number(value: object) -> float:
    # None, non-numbers, negatives, non-finite values and values too big to store are missing.
    if isinstance(value, bool) or not isinstance(value, int | float):
        return math.nan
    try:
        number = float(value)
    except OverflowError:  # an integer of hundreds of digits
        return math.nan
    return number if 0 <= number <= FLOAT32_MAX else math.nan


def _clean(values: Sequence[Any]) -> array[float]:
    return array("f", map(_number, values))


def _series(location: Any) -> HourlySeries:  # noqa: ANN401 - untrusted JSON, checked here
    units = location["hourly_units"]
    if not isinstance(units, dict):
        raise UpstreamBadResponse(UPSTREAM, f"hourly_units is {units!r}")
    for field, accepted in HOURLY_UNITS.items():
        if units.get(field) not in accepted:
            raise UpstreamBadResponse(UPSTREAM, f"{field} in {units.get(field)!r}")
    hourly = location["hourly"]
    times = hourly["time"]
    start = times[0]
    if times != list(range(start, start + SECONDS_PER_HOUR * len(times), SECONDS_PER_HOUR)):
        raise UpstreamBadResponse(UPSTREAM, "forecast hours are not consecutive")
    return HourlySeries(
        start_epoch=start,
        wind_mph=_clean(hourly["wind_speed_10m"]),
        gust_mph=_clean(hourly["wind_gusts_10m"]),
        rain_in_hr=_clean(hourly["rain"]),
        showers_in_hr=_clean(hourly["showers"]),
        snowfall_in_hr=_clean(hourly["snowfall"]),
    )


def fetch_hourly(points: Sequence[tuple[float, float]], deadline: Deadline) -> list[HourlySeries]:
    """Hourly series for each `(lat, lon)`, in request order, from one POST.

    Raises the typed errors from `clients/errors.py` or `SearchDeadlineExceeded`.
    """
    if not 1 <= len(points) <= MAX_POINTS_PER_CALL:
        raise ValueError(f"1 to {MAX_POINTS_PER_CALL} points per call, got {len(points)}")
    form = {
        "latitude": ",".join(str(lat) for lat, _ in points),
        "longitude": ",".join(str(lon) for _, lon in points),
        **PARAMS,
    }
    if settings.OPEN_METEO_API_KEY:
        form["apikey"] = settings.OPEN_METEO_API_KEY
    response = http.request(
        _client,
        "POST",
        f"{_base_url()}/v1/forecast",
        upstream=UPSTREAM,
        deadline=deadline,
        data=form,
    )
    if response.status_code != 200:
        raise UpstreamBadResponse(UPSTREAM, f"answered {response.status_code}")
    try:
        body = response.json()
        locations = body if isinstance(body, list) else [body]  # one point: a bare object
        if len(locations) != len(points):
            raise UpstreamBadResponse(UPSTREAM, f"{len(locations)} locations for {len(points)}")
        return [_series(location) for location in locations]
    # RecursionError: json.loads gives up on a deeply nested body.
    except (ValueError, KeyError, TypeError, IndexError, RecursionError) as exc:
        raise UpstreamBadResponse(UPSTREAM, f"malformed forecast: {exc!r}") from exc


def _probe(lat: float, lon: float) -> None:
    (series,) = fetch_hourly([(lat, lon)], Deadline())
    print("UTC hour          wind mph  gust mph  rain inch  showers inch  snowfall inch")
    for h in range(len(series.wind_mph)):
        when = datetime.fromtimestamp(series.start_epoch + h * SECONDS_PER_HOUR, UTC)
        print(
            f"{when:%Y-%m-%d %H:%M}  {series.wind_mph[h]:8.1f}  {series.gust_mph[h]:8.1f}"
            f"  {series.rain_in_hr[h]:9.3f}  {series.showers_in_hr[h]:12.3f}"
            f"  {series.snowfall_in_hr[h]:13.3f}"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Print one live Open-Meteo forecast.")
    parser.add_argument("--probe", required=True, metavar="LAT,LON")
    lat, lon = (float(part) for part in parser.parse_args().probe.split(","))
    settings.configure(
        OPEN_METEO_API_KEY=os.environ.get("OPEN_METEO_API_KEY", ""),
        OPEN_METEO_BASE_URL=os.environ.get("OPEN_METEO_BASE_URL", "https://api.open-meteo.com"),
    )
    _probe(lat, lon)
