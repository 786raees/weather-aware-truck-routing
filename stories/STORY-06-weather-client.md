# STORY-06 — Weather client and service (Open-Meteo)

| | |
|---|---|
| Status | Done — merged to main in bc2f658 |
| Branch | `story/STORY-06-weather-client` |
| Depends on | STORY-04 |
| External prerequisites | None (Open-Meteo free tier needs no key; tests use recorded fixtures). Optional `OPEN_METEO_API_KEY` only switches host. |
| PRD | FR-09, FR-11, FR-24 (weather rows), NFR-P6, NFR-R1, NFR-R2, NFR-R3, NFR-R5 |
| ARCHITECTURE | §2.3 (`http.py`, `errors.py`, `open_meteo.py`), §2.4 (cache, `weather.py`, `quota.py`, `deadline.py`), §4.1, ADR-03, ADR-09 |
| rule.md | §5, §6 (units in client only), §8 (all), §12 |

## Goal

Fetch hourly forecasts for many points reliably and cheaply: shared HTTP factory with
timeouts and one retry, typed errors, cache, batching, concurrency limit, quota guard and a
per-request deadline. Partial failure produces UNKNOWN, never a failed request.

## Scope

**In**
- `clients/http.py` factory (timeouts connect 5 s / read ≤ min(15, deadline), one retry for
  timeout/5xx/429 with `Retry-After` ≤ 2 s, jittered 0.4 s backoff); `clients/errors.py`
  (`UpstreamTimeout`, `UpstreamUnavailable`, `UpstreamRateLimited`, `UpstreamBadResponse`,
  `NoRouteFound`).
- `clients/open_meteo.py`: form-encoded POST, ≤ 100 points per call, params per ARCHITECTURE
  §2.3, `hourly_units` assertion (`mph`, `inch`), paid host + `apikey` when
  `OPEN_METEO_API_KEY` set.
- `services/deadline.py` (`Deadline(25 s)`, `remaining()`, `SearchDeadlineExceeded`).
- `services/quota.py`: minute/hour/day counters (600/5,000/10,000 with 10% margin), `reserve(n,
  threshold)`; heatmap callers use the 70% threshold.
- `services/weather.py`: `get_series(points, deadline, priority)` — key `wx:v1:{lat:.2f},
  {lon:.2f}`, TTL 30 min, dedupe, cache hits first, misses chunked ≤ 100 on a 3-worker pool
  behind `BoundedSemaphore(3)`, failed chunk → `Failure` for its points only.
- Recorded Open-Meteo fixtures in `tests/clients/fixtures/open_meteo/` (real responses, CC BY,
  attribution noted in the fixture README).

**Out**
- Scenario client (`clients/scenario.py`) — STORY-19 (FR-25 is built after every Must).
- Routing and geocoding clients (STORY-07, STORY-08).

## Acceptance criteria

All via `cd backend && uv run pytest tests/clients tests/services -q` (respx; no network).

1. Request shape: one POST with `latitude`/`longitude` lists, `hourly=wind_speed_10m,
   wind_gusts_10m,rain,showers,snowfall`, `wind_speed_unit=mph`, `precipitation_unit=inch`,
   `timeformat=unixtime`, `timezone=GMT`, `forecast_days=8`; 230 points → 3 requests
   (100/100/30).
2. A response with `hourly_units.wind_speed_10m == "km/h"` raises `UpstreamBadResponse`.
3. Timeout on first try then success → one retry, data returned; two timeouts →
   `UpstreamTimeout`; HTTP 500 twice → `UpstreamUnavailable`; 429 with `Retry-After: 30` → no
   retry, `UpstreamRateLimited(retry_after_s=30)`; every request carries explicit timeouts
   (asserted on the client object).
4. Cache: second `get_series` for the same points makes 0 HTTP calls; points 32.77631/-96.79691
   and 32.77629/-96.79688 share one key; TTL is 1,800 s (asserted via frozen time).
5. Dedupe: 124 checkpoints with 20 duplicate keys → 104 points requested.
6. Partial failure: 3 chunks where chunk 2 times out twice → chunks 1 and 3 return series,
   chunk 2's points are `Failure("forecast_unavailable")`, no exception escapes.
7. Concurrency: with a fake slow transport, never more than 3 Open-Meteo requests are in flight
   across two concurrent callers (instrumented counter).
8. Quota guard: with the minute counter at 530/600, a checkpoint chunk of 100 is refused at
   the 90% margin → points `Failure("quota")`; at the 70% heatmap threshold a heatmap chunk is
   refused while a checkpoint chunk of 10 still passes.
9. Deadline: with 1 s remaining, read timeout passed to httpx is ≤ 1 s; on expiry
   `SearchDeadlineExceeded` is raised.
10. `OPEN_METEO_API_KEY=x` switches host to `customer-api.open-meteo.com` and adds `apikey`.
11. No module outside `truckwx/clients` imports `httpx` (ruff `banned-api`).
12. **Live smoke (optional, manual, not in CI):** `uv run python -m truckwx.clients.open_meteo
    --probe 39.74,-104.98` prints 8 days of hourly values with units `mph`/`inch`.

## Design acceptance

n/a: no UI.

## Performance checks

- AC 7 concurrency; a timed test that 384 cached points resolve in < 50 ms.

## Tests the engineer must add

- `tests/clients/test_http.py`, `test_open_meteo.py`; `tests/services/test_weather.py`,
  `test_quota.py`, `test_deadline.py`.

## Dependencies

STORY-04 (`HourlySeries`). No keys.

## Definition of done

rule.md §13: AC met; tests and rule.md §12 checks pass; QA ≥ 97/100; design director: n/a (no
UI); rules check clean; README "External APIs" documents Open-Meteo limits, cost per location,
cache TTL, quota guard and the non-commercial reading; `story/STORY-06-weather-client` merged
with `--ff-only`, `main` pushed. Commits use `Refs: STORY-06`.
