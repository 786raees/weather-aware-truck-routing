# STORY-08 — Routing: TomTom client, three distinct routes, `/routes`

| | |
|---|---|
| Status | Done — merged to main in 899f08b |
| Branch | `story/STORY-08-routing-api` |
| Depends on | STORY-04, STORY-07 |
| External prerequisites | `TOMTOM_API_KEY` **only for AC 12** (live check). All other work uses hand-built TomTom-schema fixtures (terms forbid committing real results). |
| PRD | FR-06, FR-07 (time profile), FR-24 (no route, routing errors), NFR-P3, NFR-R1, NFR-R2 (no routing cache), NFR-R5, A-17, A-18 |
| ARCHITECTURE | §1.1, §2.3 `tomtom.py`, §2.4 `routes.py` + truck profile, §3.3, ADR-01, ADR-04, ADR-05, §9 C-2/C-3 |
| rule.md | §6, §8 (incl. routing exemption from caching), §12 |

## Goal

`POST /api/v1/routes` returns up to 3 distinct, reasonable truck routes labelled A/B/C with
geometry, per-vertex time profile and road names, so the browser can draw lines before any
weather work.

## Scope

**In**
- `clients/tomtom.py`: params per ARCHITECTURE §2.3 (truck, `vehicleWeight` from
  `TRUCK_GROSS_LB` in kg, 53 ft combo dimensions, `maxAlternatives=2` (and `0` for route A
  alone), `traffic=false`,
  `extendedRouteRepresentation=travelTime`, `sectionType=importantRoadStretch`); via-point
  variant with `maxAlternatives=0`; parse to `RouteCandidate(coords, cum_s, length_mi,
  duration_s, roads)`; no-route body → `NoRouteFound`.
- `services/routes.py`: drop > 1.5× fastest; overlap filter (> 90% within 0.1 mi → drop);
  via-point fallback (midpoint ±20% of O–D distance, clamped 40–200 mi, one retry at ±25%
  clamped 80–300 mi, ≤ 5 TomTom HTTP requests total, retries included); four calls at once
  (route A alone, route A with alternatives, a via-point each side) answered within a
  2.7 s budget, 4.5 s at worst (ARCHITECTURE ADR-13, amended 2026-12-06 for NFR-P3); A/B/C
  by ascending duration; two longest road numbers; RDP simplify at 30 m keeping `cum_s`;
  `notice` `fewer_routes` or `fewer_routes_in_time` when < 3.
- `POST /api/v1/routes` serializer (origin/destination lat/lon within lower-48 rectangle,
  label), `same_place` when < 1 mi apart, `profile` and `attribution` fields. **No server-side
  routing cache.**
- Route-set validator reused by STORY-09/10 (≤ 3 routes, ≤ 10,000 vertices, `cum_s`
  non-decreasing and parallel, body ≤ 2 MB).

**Out**
- Weather, assessments, UI.

## Acceptance criteria

`cd backend && uv run pytest tests/clients/test_tomtom.py tests/services/test_routes.py tests/api/test_routes.py -q`.

1. TomTom request (respx-asserted) contains `travelMode=truck`, `vehicleCommercial=true`,
   `vehicleWeight=36287` (80,000 lb → kg via the `units.py` constant), `maxAlternatives=2`
   on the alternatives call and `0` on route A's call and the via-point calls,
   `traffic=false`, `extendedRouteRepresentation=travelTime`, `avoid=borderCrossings`
   (main and via calls), `sectionType=country`, `key` from env. *Amended in review round 1
   (QA F1):* a returned route with a non-US country section, no country section, or a
   vertex outside the lower-48 rectangle is dropped; a via try whose route is dropped counts
   as a failed try. Live: Brownsville TX → Laredo TX, El Paso TX → San Diego CA and Detroit
   MI → Buffalo NY return routes with no MEX- or Canadian roads. *Amended in review round
   3 (QA 7):* also `avoid=ferries` and `sectionType=ferry`; a route with a ferry section is
   dropped the same way, so Isle Royale MI → Duluth MN is 422 `no_route` (live).
2. Fixture with 3 distinct routes → 200 with routes `A`, `B`, `C` sorted by `duration_s`,
   `coordinates` `[lon, lat]` at 5 dp, `cum_s` same length and non-decreasing, `roads` like
   `["US-287 N", "I-25 N"]`, `notice: null`, `profile.gross_weight_lb == 80000`.
3. Route A's call, the alternatives call and both first via-point calls are in flight
   together (ADR-13, amended for the 2.7 s budget). Alternatives back within the budget
   are the answer, topped up from via routes when short; otherwise at the budget route A
   plus the via routes back are the answer, late answers dropped and not awaited; route A
   late → the first main call to answer, up to the cap. Grace: fewer than 2 distinct
   routes at the budget → calls in flight are waited for until there are 2, the
   alternatives answer, or the 4.5 s cap (virtual clock: a via at 3.0 s → 2 routes at 3.0
   s; nothing by 4.5 s → 1 route at 4.5 s; alternatives at 3.8 s → 3 routes at 3.8 s; 2
   routes at the budget → answered at 2.7 s). *Hard cap (review round 3):* 4.5 s ends
   every search: route A at 8.0 s, alternatives at 9.0 s, vias at 1.0 s → the via routes
   at 4.5 s; no via route either → `UpstreamTimeout` (`routing`) at 4.5 s, and via the API
   a never-answering TomTom → 504 `upstream_timeout` `{"upstream": "routing"}` in under 6
   s, not 25 s. Late answers are not prepared once the search answered, and the response
   does not wait for them (real-thread test). Fixture returning 1 route → the two
   via-point routes are used; distinct results → 3 routes; if both via routes overlap >
   90% with the first → one wider retry (the 5-request cap leaves room for one, and only
   if it can be back within the budget; a side whose try errored is retried before a side
   with a duplicate), then `notice.code == "fewer_routes"` and the message "Only 1
   distinct route exists between these places." (singular/plural correct); never a
   duplicate route. *Honest notice (review round 3):* `fewer_routes` only when every call
   (alternatives, both vias, the retry if started) answered; with a call still out,
   dropped at the budget or the cap, or the alternatives failed → `fewer_routes_in_time`,
   "Showing the N routes found in time; more may exist." *Errors (review round 4,
   superseding round 1's per-side rule):* a search fails only when no route was kept. A
   failed via side never fails a search with a route: route A plus a 503 side and a
   duplicate side → 200 with 1 route and `fewer_routes_in_time`; route A at 8 s,
   alternatives at 9 s, left via 503 and right via a route at 1 s → 200 with 1 route and
   `fewer_routes_in_time` at 4.5 s. A side whose retry answers is not failing: left 503
   then left retry OK, right duplicates → 200 with 2 routes and "Only 2 distinct
   routes…".
4. A candidate with duration 1.6× the fastest is dropped; one at 1.5× is kept.
5. Overlap: two fixtures sharing 91% of length → one dropped; 89% → both kept.
6. Total TomTom HTTP requests per search ≤ 5 in every fixture path, the shared client's
   retries included (counted per HTTP request; 4 per search, 5 with route A's client
   retry or the via retry, never both; late calls count even when their answer is
   dropped). The alternatives and via calls are never retried by the client: all-5xx and
   429 with `Retry-After: 1` send exactly 5 requests (route A twice).
7. Same place: origin and destination 0.5 mi apart → 400 `same_place`; 1.5 mi → proceeds.
8. Origin outside the lower-48 rectangle → 400 `invalid_input` with field error.
9. TomTom no-route body → 422 `no_route` with message "No drivable route between these
   places."; timeout → 504 `upstream_timeout` (`upstream: routing`); 5xx → 502; 429 → 503
   with `Retry-After`; each with ≤ 5 HTTP requests. No route kept and a main call still
   out at the 4.5 s cap → 504 `upstream_timeout` (`upstream: routing`), whatever the via
   calls returned (route A and alternatives at 8 s and 9 s with both vias 503; via the
   API, both main calls hanging and both vias 503 → 504 in under 6 s). Every call failing
   → route A's own error. A no-route answer from either main call → 422 `no_route` at
   once (route A no-route at 0.2 s, alternatives at 9 s → raised at 0.2 s). No request
   goes out after the answer (real-thread test).
10. Two identical requests make the same TomTom calls twice (route A, alternatives and two
    via-point calls each; no routing cache; NFR-R2, rule.md §8).
11. RDP simplification of a 1,000 mi fixture keeps ≤ 4,000 vertices per route, keeps the first
    and last vertex, and the simplified `cum_s` still ends at `duration_s`.
12. **Live (once `TOMTOM_API_KEY` exists; manual, results not committed):** for Dallas TX →
    Denver CO, Chicago IL → Atlanta GA, Los Angeles CA → Phoenix AZ, Denver CO → Chicago IL and
    Seattle WA → Salt Lake City UT, `/routes` returns 3 routes (or a correct `fewer_routes`
    or `fewer_routes_in_time` notice) with pairwise overlap < 90%, and p50 latency ≤ 3 s
    across the five (NFR-P3, server side); no search takes longer than the 4.5 s hard cap
    plus processing. Round 3 run (2026-12-06, in-process, with the three border trips):
    median 2.74 s, max 3.98 s; 3 routes on 5 of 8, the rest 2 with the right notice.
    Record the results table in the PR notes.

- AC 12, deployed run (2026-12-06, https://truckwx.vercel.app after the merge at 899f08b;
  `backend/scripts/measure_routes.py --base-url`, three runs of the five trips from the
  developer's machine in Pakistan). **The server-side p50 meets NFR-P3: 2.75 s (< 3 s).** All
  15 searches returned 200 with 3 routes and no notice. Server is the `Server-Timing` header;
  wall adds the network from this client (about 0.6-1.1 s).

  | Trip | Run 1 server / wall (s) | Run 2 | Run 3 | KB raw / gzip |
  |---|---|---|---|---|
  | Dallas TX -> Denver CO | 2.75 / 3.87 | 2.75 / 3.72 | 2.75 / 3.46 | 57 / 17 |
  | Chicago IL -> Atlanta GA | 2.74 / 3.73 | 2.74 / 3.64 | 2.74 / 3.71 | 79 / 26 |
  | Los Angeles CA -> Phoenix AZ | 2.43 / 3.19 | 2.60 / 3.23 | 2.65 / 3.31 | 35 / 12 |
  | Denver CO -> Chicago IL | 2.77 / 3.46 | 2.77 / 3.43 | 2.77 / 3.46 | 76 / 26 |
  | Seattle WA -> Salt Lake City UT | 3.81 / 4.78 | 3.69 / 4.36 | 3.67 / 4.35 | 95 / 33 |

  Server p50 2.75 s in each run and over all 15 (range 2.43-3.81 s, under the 4.5 s cap);
  wall p50 3.64 s. Four trips repeat their server time to within 10 ms across runs
  (2.74-2.77 s); routing is not cached (NFR-R2), and the cause of the steadiness was not
  isolated.
  Cold start: the first request of run 1 (Dallas, a few minutes after the deploy job
  finished) took 2.75 s server and 3.87 s wall, 0.15-0.4 s more wall than the same trip
  later; a request after a long idle was not measured, so the cold-start cost beyond that
  is not known. Seattle -> Salt Lake City is the slowest at 3.7-3.8 s server, but the
  median is the NFR-P3 measure.

## Design acceptance

n/a: no UI.

## Performance checks

- AC 11 payload size; AC 12 latency.

## Tests the engineer must add

- `tests/clients/test_tomtom.py` (params, parse, no-route, errors), `tests/services/
  test_routes.py` (filters, fallback, labels, call cap, simplify), `tests/api/test_routes.py`
  (validation, errors, no cache), route-set validator tests.

## Dependencies

STORY-04 (geometry, simplify), STORY-07 (error handler, throttles). External: TomTom key for
AC 12 only.

## Definition of done

rule.md §13: AC met (AC 12 pending until the key exists, then verified); tests and rule.md §12
checks pass; QA ≥ 97/100; design director: n/a (no UI); rules check clean; README documents
TomTom limits, terms reading (no caching, fixtures hand-built), the fixed 80,000 lb profile
(A-18) and the fallback; `story/STORY-08-routing-api` merged with `--ff-only`, `main` pushed.
Commits use `Refs: STORY-08`.
