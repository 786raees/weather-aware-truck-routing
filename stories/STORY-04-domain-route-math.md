# STORY-04 — Domain: sampling, attribution, ETA and forecast-hour alignment

| | |
|---|---|
| Status | Done — merged to main in 88bed05 |
| Branch | `story/STORY-04-domain-route-math` |
| Depends on | STORY-03 |
| External prerequisites | None |
| PRD | FR-07, FR-08, FR-09, FR-11 (beyond range), FR-19/FR-20 (slot rule), A-02, A-07, A-14 |
| ARCHITECTURE | §2.2 `geometry.py`, `sampling.py`, `eta.py`, `forecast.py`, `lattice.py`; ADR-08 |
| rule.md | §6 (units, aware datetimes, time passed in), §7 (ETA sampling, mile attribution), §12 |

## Goal

Turn a route geometry with its time profile into checkpoints (mile, position, ETA, attributed
miles) and pick the right forecast values for each ETA. Pure functions; no UI.

## Scope

**In**
- `geometry.py`: haversine, cumulative miles, `k = length_mi / geometric_length` scaling,
  point-at-mile (binary search + linear interpolation), RDP simplify keeping `cum_s`.
- `sampling.py`: mile marks `0, N, 2N, … ≤ L` plus `L` when `L − last > 0.01`; attribution
  `attr[i] = (m[i+1] − m[i−1]) / 2` with half-gap ends; stretch boundaries for map colouring.
- `eta.py`: `seconds_at_mile(profile, mile)`; `eta = departure + seconds`; input validation
  (non-decreasing `cum_s`).
- `forecast.py`: `HourlySeries` (start epoch + float arrays for wind, gust, rain, showers,
  snowfall); slot `[H, H+1)` with `H = floor_hour_utc(t)`; rain = `rain[H+1] + showers[H+1]`;
  snow = `snowfall[H+1]`; wind = `max(wind[H], wind[H+1])`; gust = `gust[H+1]`; outside series
  → UNKNOWN `beyond_forecast_range`.
- `lattice.py`: node `(i, j)` ↔ lat/lon with `Δ = 0.5°`, origin `(24.0, −125.0)`.

**Out**
- Fetching forecasts (STORY-06), summaries and ranking (STORY-05).

## Acceptance criteria

All via `cd backend && uv run pytest tests/domain -q`.

1. A synthetic straight route of 612 mi at N = 25 gives 26 checkpoints at miles 0, 25, …, 600,
   612. N = 10 gives 63 (0 … 610, 612). N = 50 gives 14 (0 … 600, 612).
2. L = 600 at N = 25 gives 25 checkpoints with no duplicate at 600; L = 600.005 also gives 25;
   L = 8 at N = 25 gives 2 (0, 8).
3. Property test (hypothesis, random L in [1, 3,500] and N ∈ {10, 25, 50}): attributed miles
   sum to L within 1e-9; marks strictly increasing; first = 0, last = L.
4. With provider `length_mi` 1% larger than the geometric length, mile markers are scaled so
   the last checkpoint's mile equals `length_mi` exactly; a `k` outside 1 ± 0.005 is logged
   (returned as a flag; no I/O in domain) and still served.
5. Point-at-mile on a two-segment polyline returns the correct interpolated coordinate (fixture
   with known answer, tolerance 1e-6°), measured along the road, not straight-line.
6. ETAs: non-decreasing along a route (property test); the last checkpoint ETA equals
   `departure + duration_s` within 1 s; a decreasing `cum_s` input raises `ValueError`.
7. Hour alignment (fixed fixture series, departure passed in, aware datetimes): ETA 14:20 UTC
   uses slot 14:00–15:00 with rain = `rain[15:00] + showers[15:00]`, snow = `snowfall[15:00]`,
   wind = `max(wind[14:00], wind[15:00])`, gust = `gust[15:00]`.
8. Moving departure +3 h moves every checkpoint's slot by exactly +3 h.
9. ETA whose slot end lies past the series → UNKNOWN with `beyond_forecast_range`; slot start
   before the series start → same.
10. A naive datetime passed to any function raises `ValueError` (rule.md §6).
11. Lattice: node ↔ lat/lon round-trips for 1,000 random lower-48 points; `(24.0, −125.0)` is
    node `(0, 0)`.
12. 100% branch coverage and `mypy --strict` on the new modules; purity test still passes.

## Design acceptance

n/a: no UI.

## Performance checks

- Sampling 3 routes × 1,500 mi at N = 10 with 10k vertices each runs in < 50 ms
  (pytest-benchmark or a timed test with generous margin).

## Tests the engineer must add

- `tests/domain/test_sampling.py`, `test_geometry.py`, `test_eta.py`, `test_forecast.py`,
  `test_lattice.py` (AC 1–11), hypothesis properties for AC 3 and 6.

## Dependencies

STORY-03 (UNKNOWN reason type and `Classification`).

## Definition of done

rule.md §13: AC met; tests and all rule.md §12 checks pass; QA ≥ 97/100; design director: n/a
(no UI); rules check clean; README documents mile attribution (A-14) and the forecast-slot rule
(ADR-08); `story/STORY-04-domain-route-math` merged with `--ff-only`, `main` pushed. Commits
use `Refs: STORY-04`.
