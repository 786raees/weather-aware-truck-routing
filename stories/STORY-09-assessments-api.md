# STORY-09 — Assessment service and `/assessments`

| | |
|---|---|
| Status | Done — merged to main in 3530b5b |
| Branch | `story/STORY-09-assessments-api` |
| Depends on | STORY-05, STORY-06, STORY-08 |
| External prerequisites | None for AC 1–12 (fake routing + recorded Open-Meteo fixtures). AC 13 needs `TOMTOM_API_KEY`. |
| PRD | FR-02 (server validation), FR-03 (server validation), FR-04, FR-07, FR-08, FR-09, FR-10, FR-11, FR-12, FR-13, FR-14, FR-15, FR-24 (weather rows), NFR-P4, NFR-P5, NFR-R3 |
| ARCHITECTURE | §1.1, §2.4 `assessment.py`, §3.4, §6 |
| rule.md | §6, §7, §8 (partial failure → UNKNOWN), §12 |

## Goal

`POST /api/v1/assessments` takes the browser-held route set plus departure, load and interval
and returns checkpoints, summaries, ranking, explanation and partial-data info. Re-scoring for
a new load or interval never calls the routing API.

## Scope

**In**
- `services/assessment.py`: sample → ETA → slot alignment → `get_series` (checkpoint priority)
  → classify → summarise → rank → explain; deadline passed through.
- Serializer: `routes` (STORY-08 validator), `departure_at` (aware ISO 8601, now − 15 min …
  now + 48 h with injected clock), `timezone` (valid IANA), `load_lb` integer 0–80,000,
  `interval_mi ∈ {10, 25, 50}`, `scenario` `null` only (other values → 400 until STORY-19).
- Response exactly per ARCHITECTURE §3.4: pre-rounded numbers, instants in the trip timezone,
  `driver_text` (e.g., "Wind 47 mph with 42,000 lb load → No Travel (load rule)"),
  `unknown_reason`, `badges`, `recommendation.state`, `partial_data`, `attribution`.
- **Fixture export:** management command `uv run python manage.py export_api_fixtures` that runs
  the real pipeline over hand-built TomTom-schema routes and recorded/edited Open-Meteo series
  and writes contract-true JSON to `frontend/src/test/fixtures/api/`:
  `reference` (Dallas → Denver; mixed Moderate/High/Severe incl. one load-rule escalation and
  one UNKNOWN), `all_no_travel`, `partial` (3 UNKNOWN of 26), `withheld`, `fewer_routes`,
  `low_confidence` (winner 18% UNKNOWN), `long_trip` (> 48 h driving). Each file holds the
  `routes` and `assessments` responses (heatmap added in STORY-10).

**Out**
- Heatmap (STORY-10), scenario (STORY-19), UI.

## Acceptance criteria

`cd backend && uv run pytest tests/services/test_assessment.py tests/api/test_assessments.py -q`
(frozen clock, no network).

1. Reference fixture, `interval_mi=25`, 612 mi route → 26 checkpoints for that route; ETAs
   non-decreasing; last ETA = `arrival_at`; every instant has the trip-timezone offset.
2. `load_lb=42000` with a 47 mph checkpoint → `level == "NO_TRAVEL"`, `drivers[0].load_rule ==
   true`, `driver_text` mentions the load rule; same request with 20,000 lb → `SEVERE`.
3. Changing `load_lb` or `interval_mi` triggers 0 routing client calls (fake asserts) and, for
   a load change, 0 Open-Meteo calls (cache warm).
4. Validation → 400 `invalid_input` with field errors: departure 49 h ahead; 20 min in the
   past; naive timestamp; `load_lb` 80,001, −1, 4.5; `interval_mi` 30; unknown timezone;
   route set with decreasing `cum_s`; body > 2 MB (413 or 400 per DRF, documented).
5. Partial: weather fails for one chunk → 200, those checkpoints `level == "UNKNOWN"`,
   `unknown_reason == "forecast_unavailable"`, `partial_data.unknown_checkpoints == 3`,
   `unknown_mi` correct.
6. All weather fails → 200, every checkpoint UNKNOWN, `recommendation.state == "WITHHELD"`,
   explanation uses withheld wording.
7. All routes cross ≥ 55 mph wind → `state == "LEAST_RISK"`, every route badge contains
   `NO_TRAVEL`, `no_travel_stretches` populated with mile range, ETA window and cause.
8. Low-confidence fixture → `low_confidence == true` and the coverage sentence with both
   percentages.
9. Numbers in `explanation` equal the pre-rounded numbers in `summary` (reuse the STORY-05
   parser helper on the API response).
10. 25 s deadline exceeded (fake slow client) → 504 `search_deadline_exceeded`.
11. `uv run python manage.py export_api_fixtures --check` exits 0 when committed fixtures match
    the current pipeline output and non-zero after a deliberate change (CI runs `--check`).
12. Warm-cache timing test: reference request with all series cached completes in < 300 ms
    server-side on the CI runner (NFR-P4 warm, assessments part).
13. **Live (once `TOMTOM_API_KEY` exists; manual):** on the deployed app, `/routes` then
    `/assessments` for Dallas → Denver, 25 mi, cold cache: assessments ≤ 1.5 s p50 over 5 runs
    with fresh departures; changing load returns in ≤ 1 s (NFR-P5).

## Verification

- AC 1: Dallas → Denver cannot be a 612 mi route (the straight line alone is about 663 mi),
  so the reference fixture's routes are 720.6, 728.8 and 836.0 mi and AC 1 checks their
  checkpoint counts against `mile_marks`, ETAs, arrival and offsets. The 26-checkpoint case
  runs on a 612 mi route (`tests/services/test_assessment.py`) and on the 603.2 mi route A of
  the `partial` fixture (Denver → Kansas City), where AC 5's 3 UNKNOWN of 26 also live.
- AC 13, local live run (2026-12-06, before review): in-process Django test client on this
  machine with the real `TOMTOM_API_KEY`, against live TomTom and Open-Meteo,
  `backend/scripts/measure_assessments.py`, Dallas → Denver at 25 mi, weather cache emptied
  before each run, fresh departures, runs a minute apart. Server time (`Server-Timing`):

  | Run | /routes | /assessments cold | load change | interval 25 → 10 |
  |---|---|---|---|---|
  | 1 | 2.76 s (3 routes) | 1.79 s | 0.03 s | 1.32 s |
  | 2 | 2.77 s (3 routes) | 1.17 s | 0.03 s | 1.08 s |
  | 3 | 2.74 s (3 routes) | 1.50 s | 0.03 s | 1.17 s |
  | 4 | 2.86 s (2 routes) | 1.14 s | 0.02 s | 0.83 s |
  | 5 | 2.75 s (3 routes) | 1.06 s | 0.03 s | 1.13 s |

  p50: cold `/assessments` 1.17 s (target 1.5 s), load change 0.03 s (target 1 s),
  interval change 1.13 s (target 3 s), `/routes` + cold `/assessments` 3.99 s (NFR-P4's 6 s
  also covers `/heatmap`, which runs alongside). No checkpoint was UNKNOWN.

- AC 13, production run (2026-12-07, after the merge to `main` and the green deploy):
  `uv run python scripts/measure_assessments.py --base-url https://truckwx.vercel.app`,
  Dallas → Denver at 25 mi, fresh departures, runs 65 s apart. Server time (`Server-Timing`):

  | Run | /routes | /assessments cold | load change | interval 25 → 10 |
  |---|---|---|---|---|
  | 1 | 2.75 s (3 routes) | 0.21 s (0 UNKNOWN) | 0.02 s | 0.64 s |
  | 2 | 2.78 s (3 routes) | 0.02 s (0 UNKNOWN) | 0.02 s | 0.04 s |
  | 3 | 2.75 s (3 routes) | 0.02 s (0 UNKNOWN) | 0.02 s | 0.04 s |
  | 4 | 2.75 s (3 routes) | 0.02 s (0 UNKNOWN) | 0.07 s | 0.04 s |
  | 5 | 2.75 s (3 routes) | 0.02 s (0 UNKNOWN) | 0.02 s | 0.04 s |

  p50: `/routes` 2.75 s, `/assessments` 0.02 s, load change 0.02 s (target 1 s), interval
  change 0.04 s (target 3 s); `/routes` + `/assessments` 2.77 s against NFR-P4's 6 s (which
  also covers `/heatmap`, not measured here). Targets met, but read the numbers with care:
  the weather cache is per instance and cannot be emptied from outside, so only run 1 could
  have been cold, and even it was not clearly so. Its 0.21 s is far below the 1.1-1.8 s of
  the local cold runs, so the instance probably already held the Dallas → Denver checkpoints
  from earlier traffic, and run 1's 0.64 s interval change is the only sign of real
  Open-Meteo fetches. Runs 2-5 are warm. This table shows the deployed app meets the
  targets warm and that the routing call dominates; the cold figure that counts is the local
  one above. Round trip from this machine was not measured, only server time.

## Design acceptance

n/a: no UI. (The design director reviews `driver_text` and explanation wording in STORY-16.)

## Performance checks

- AC 12, AC 13.

## Tests the engineer must add

- `tests/services/test_assessment.py`, `tests/api/test_assessments.py` (every AC),
  `tests/test_export_fixtures.py` (`--check` mode).

## Dependencies

STORY-05, STORY-06, STORY-08. External: TomTom key for AC 13 only.

## Definition of done

rule.md §13: AC met (AC 13 pending until keys exist); tests and rule.md §12 checks pass; QA
≥ 97/100; design director: n/a (no UI); rules check clean; README documents the endpoint and
the fixture export command; `story/STORY-09-assessments-api` merged with `--ff-only`, `main`
pushed. Commits use `Refs: STORY-09`.
