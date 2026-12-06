# Open-Meteo fixtures

Real responses from `POST https://api.open-meteo.com/v1/forecast`, recorded 2026-12-06 with
the parameters `truckwx/clients/open_meteo.py` sends
(`hourly=wind_speed_10m,wind_gusts_10m,rain,showers,snowfall`, `wind_speed_unit=mph`,
`precipitation_unit=inch`, `timeformat=unixtime`, `timezone=GMT`, `forecast_days=8`):

| File | Points (`lat,lon`) |
|---|---|
| `three_points.json` | 32.78,-96.8 (Dallas); 39.74,-104.98 (Denver); 41.88,-87.63 (Chicago) |
| `one_point.json` | 39.74,-104.98 (Denver): a single point comes back as a bare object, not a list |

Weather data by [Open-Meteo.com](https://open-meteo.com/), licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The files are unmodified; tests
edit copies in memory.
