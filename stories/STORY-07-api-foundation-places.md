# STORY-07 — API foundation and place search (Geoapify + timezones)

| | |
|---|---|
| Status | Done — merged to main in 51cb9da |
| Branch | `story/STORY-07-api-foundation-places` |
| Depends on | STORY-06 |
| External prerequisites | `GEOAPIFY_API_KEY` **only for AC 11** (live check). All other work uses recorded fixtures and mocks. |
| PRD | FR-01 (backend), FR-02 (timezone of a place), FR-24 (error shapes), NFR-P6, NFR-P9, NFR-R1, NFR-R2, NFR-R4, §3.6, A-08, A-12 |
| ARCHITECTURE | §2.3 `geoapify.py`, §2.5 (error model, throttling), §2.6, §3.1–3.2, ADR-02 |
| rule.md | §5, §6 (DRF validation, error shape, 502/503/504), §8, §12 |

## Goal

Provide the shared API plumbing (error handler, throttles, deadline wiring) and
`GET /api/v1/places`, returning lower-48 suggestions with their IANA timezone.

## Scope

**In**
- `api/errors.py`: DRF exception handler producing `{"error": {"code", "message", "details"?}}`
  for every row of ARCHITECTURE §2.5; request id on 500s; never a 500 for upstream failures.
- `api/throttling.py`: `WindowRateThrottle` scopes `routes` 30/10 min, `assessments+heatmap`
  240/10 min, `places` 300/10 min, keyed by client IP with `NUM_PROXIES=1`.
- `clients/geoapify.py` (filter `countrycode:us`, `limit=8`; at most 5 results kept, those
  outside the lower-48 rectangle `-124.85,24.40,-66.88,49.39` dropped in the client. The
  rectangle is not sent as a filter: measured 2026-12-06, it made Geoapify take 8–10 s on
  street addresses, about 1 s without it).
- `services/places.py`: normalise query, cache `geo:v1:{sha1}` 24 h, `timezonefinder`
  (`in_memory=True`, created once) adds `timezone`.
- `GET /api/v1/places?q=` per ARCHITECTURE §3.2.
- Recorded Geoapify fixtures (e.g., `dall`, `chicago`, `honolulu`, `toronto`).

**Out**
- `/routes`, `/assessments`, `/heatmap` (STORY-08/09/10).

## Acceptance criteria

`cd backend && uv run pytest tests/api tests/clients/test_geoapify.py tests/services/test_places.py -q`.

1. `GET /api/v1/places?q=dall` (fixture) → 200, ≤ 5 results, first `label` "Dallas, TX, USA",
   `timezone` "America/Chicago", lat/lon numbers.
2. `q` of 2 characters or 101 characters → 400 `invalid_input` with `details.fields.q`.
3. Honolulu and Toronto fixture results are excluded (A-08); a query with only such results
   returns `{"results": []}` with 200.
4. Timezones: Denver → `America/Denver`, Phoenix → `America/Phoenix`, El Paso →
   `America/Denver`, Chicago → `America/Chicago`.
5. Same normalised query twice (`" Dall "` and `"dall"`) → one upstream call.
6. Upstream timeout → 504 `upstream_timeout` `{"upstream": "geocoding"}`; 5xx → 502
   `upstream_unavailable`; 429 → 503 `upstream_quota_exhausted` with `Retry-After` header.
7. Throttle: request 301 within 10 min from one IP → 429 `rate_limited` with `retry_after_s`
   and `Retry-After`; a different `X-Forwarded-For` client is unaffected.
8. An unexpected exception in a view → 500 `internal_error` with a request id logged; response
   body has no stack trace.
9. The Geoapify key never appears in any response body or log line (test captures logs).
10. Every error response in this story matches one JSON schema (shared test helper reused by
    later stories).
11. **Live (once `GEOAPIFY_API_KEY` exists; manual):** on the deployed app,
    `curl '<url>/api/v1/places?q=dall'` returns Dallas, TX with `America/Chicago` in
    < 500 ms p50 over 10 calls with distinct queries (NFR-P9).

## Verification

- AC 11, local live run (2026-12-06, before review round 1): Django `runserver` on this
  machine with the real `GEOAPIFY_API_KEY`, against the live Geoapify API.
  `GET /api/v1/places?q=dall` → 200, first result "Dallas, TX, USA", `America/Chicago`.
  Ten distinct uncached queries (denver, phoenix, el paso, chicago, memphis, atlanta,
  portland, seattle, boise, amarillo): all 200, p50 ≈ 445 ms (330–754 ms). A repeated
  (cached) `dall` answered in 8.6 ms. The key appeared in no response and no server log
  line.
- Geoapify filter, review round 3 (2026-12-06, live, seconds per call straight to Geoapify
  with `limit=5`): `countrycode:us|rect:…` → `countrycode:us` alone. "100 main st" 9.6 / 9.3
  → 1.1 / 0.8; "250 main st" 8.9 → 0.9; "1600 pennsylvania" 8.2 / 7.6 → 6.7 / 6.8 (slow
  with any filter); dall 0.58 → 0.53; denv 0.54 → 0.36; brooklyn 0.64 → 0.58; new york
  0.41 → 0.95. Through `/api/v1/places` after the change (fresh cache): 1600 pennsylvania
  7.0, 100 main st 0.9, 250 main st 1.1, dall 0.33, denv 0.42, brooklyn 0.66, new york 1.2,
  nevada 1.2; all 200.
- Review round 4 (2026-12-06, live, local `runserver`, fresh cache): dallas → "Dallas, TX,
  USA", "Dallas County, TX, USA" (1.2 s); boise → "Boise, ID, USA", "Boise County, ID, USA";
  new mexico → `[]`; new mex, north caro, west virg → 5 places each, one call; brooklyn,
  walmart dallas, nevada, 1600 pennsylvania (6.7 s), 100 main st all 200. 301st request from
  one IP → 429 with `Retry-After`; another IP 200; spoofed `X-Forwarded-For` still 429. The
  key appeared in no response and no server log line. A real local server dripping its
  headers or body is cut off within 0.5 s of a 1 s deadline (tests); before the fix the same
  test never ended.
- AC 11, deployed run (2026-12-06, https://truckwx.vercel.app after the merge at 51cb9da;
  `curl -w` from the developer's machine in Pakistan; requests enter Vercel at `bom1` and
  run in `iad1`). **The p50 misses the 500 ms target: 1.14 s.** Every result was 200 with
  the expected place first (Tulsa, OK, `America/Chicago`; Reno, NV, `America/Los_Angeles`).

  | Query | Kind | Status | Total (s) |
  |---|---|---|---|
  | tulsa | uncached | 200 | 1.44 |
  | omaha | uncached | 200 | 1.37 |
  | reno | uncached | 200 | 1.04 |
  | albuquerque | uncached | 200 | 0.97 |
  | savannah | uncached | 200 | 1.35 |
  | spokane | uncached | 200 | 1.09 |
  | fargo | uncached | 200 | 1.19 |
  | laredo | uncached | 200 | 1.24 |
  | duluth | uncached | 200 | 1.00 |
  | billings | uncached | 200 | 0.99 |
  | tulsa, omaha, reno, tulsa, omaha | cached repeat | 200 | 0.50, 0.47, 0.46, 0.47, 0.48 |
  | lubbock | cold start, first request after 20 min idle | 200 | 4.13 |
  | waco | uncached, right after the cold start | 200 | 11.12 |
  | waco, lubbock | cached repeat, warm again | 200 | 0.43, 0.46 |

  p50 of the 10 uncached queries: 1.14 s (0.97–1.44 s). The deploy job's smoke check saw
  the fresh deploy's first request (`/api/v1/health`, which loads Django and
  `timezonefinder`) at 0.99 s from a GitHub runner. Of each time, about 0.46–0.50 s is the
  network from this client: `/api/v1/health`, the static index and cached answers all
  take that long. The rest, 0.5–0.95 s, is the function's call to Geoapify from `iad1`
  (locally the whole request took 0.33–0.75 s). The 11.1 s `waco` came once, right after
  the cold start, and did not repeat (0.43 s cached, and the next uncached queries took
  1.0–1.7 s); its cause was not isolated. Without this client's network time the p50 is an
  estimated 0.6–0.7 s, still above 500 ms.
## Design acceptance

n/a: no UI.

## Performance checks

- AC 11 (autocomplete latency). Cached query < 20 ms in a timed test.

## Tests the engineer must add

- `tests/api/test_errors.py`, `test_throttling.py`, `test_places.py`;
  `tests/clients/test_geoapify.py`; `tests/services/test_places.py`; shared error-shape helper.

## Dependencies

STORY-06 (HTTP factory, errors, deadline). External: Geoapify key for AC 11 only.

## Definition of done

rule.md §13: AC met (AC 11 recorded as pending until the key exists, then verified); tests and
rule.md §12 checks pass; QA ≥ 97/100; design director: n/a (no UI); rules check clean; README
lists Geoapify limits, attribution requirement and the env var;
`story/STORY-07-api-foundation-places` merged with `--ff-only`, `main` pushed. Commits use
`Refs: STORY-07`.
