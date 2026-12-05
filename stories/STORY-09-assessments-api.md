# STORY-09 — Assessment service and `/assessments`

| | |
|---|---|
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
