# STORY-08 — Routing: TomTom client, three distinct routes, `/routes`

| | |
|---|---|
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
  clamped 80–300 mi, ≤ 5 TomTom calls total); four calls at once (route A alone, route A
  with alternatives, a via-point each side) answered within a 2.7 s budget (ARCHITECTURE
  ADR-13, amended 2026-12-06 for NFR-P3); A/B/C by ascending duration; two longest road numbers; RDP simplify at 30 m
  keeping `cum_s`; `notice` `fewer_routes` when < 3.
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
   MI → Buffalo NY return routes with no MEX- or Canadian roads.
2. Fixture with 3 distinct routes → 200 with routes `A`, `B`, `C` sorted by `duration_s`,
   `coordinates` `[lon, lat]` at 5 dp, `cum_s` same length and non-decreasing, `roads` like
   `["US-287 N", "I-25 N"]`, `notice: null`, `profile.gross_weight_lb == 80000`.
3. Route A's call, the alternatives call and both first via-point calls are in flight
   together (ADR-13, amended for the 2.7 s budget). Alternatives back within the budget are
   the answer, topped up from via routes when short; otherwise at the budget route A plus
   the via routes back are the answer, late answers dropped and not awaited; route A late
   → the first main call to answer. Grace: fewer than 2 distinct routes at the budget →
   calls in flight are waited for until there are 2, the alternatives answer, or the
   4.5 s cap (virtual clock: a via at 3.0 s → 2 routes at 3.0 s; nothing by 4.5 s → 1
   route at 4.5 s; alternatives at 3.8 s → 3 routes at 3.8 s; 2 routes at the budget →
   answered at 2.7 s). Fixture returning 1 route → the two via-point routes
   are used; distinct results → 3 routes; if both via routes overlap > 90% with the first
   → one wider retry (the 5-call cap leaves room for one, and only if it can be back
   within the budget), then `notice.code == "fewer_routes"` and the
   message "Only 1 distinct route exists between these places." (singular/plural
   correct); never a duplicate route. A via-point failure fails the search only when its
   side's latest try failed and routes are missing (review round 1, QA F2): left 503 then
   left retry OK, right duplicates → 200 with 2 routes and "Only 2 distinct routes…".
4. A candidate with duration 1.6× the fastest is dropped; one at 1.5× is kept.
5. Overlap: two fixtures sharing 91% of length → one dropped; 89% → both kept.
6. Total TomTom calls per request ≤ 5 in every fixture path (counted; 4 per search, 5 with
   the retry; late calls count even when their answer is dropped).
7. Same place: origin and destination 0.5 mi apart → 400 `same_place`; 1.5 mi → proceeds.
8. Origin outside the lower-48 rectangle → 400 `invalid_input` with field error.
9. TomTom no-route body → 422 `no_route` with message "No drivable route between these
   places."; timeout → 504 `upstream_timeout` (`upstream: routing`); 5xx → 502; 429 → 503
   with `Retry-After`.
10. Two identical requests make the same TomTom calls twice (route A, alternatives and two
    via-point calls each; no routing cache; NFR-R2, rule.md §8).
11. RDP simplification of a 1,000 mi fixture keeps ≤ 4,000 vertices per route, keeps the first
    and last vertex, and the simplified `cum_s` still ends at `duration_s`.
12. **Live (once `TOMTOM_API_KEY` exists; manual, results not committed):** for Dallas TX →
    Denver CO, Chicago IL → Atlanta GA, Los Angeles CA → Phoenix AZ, Denver CO → Chicago IL and
    Seattle WA → Salt Lake City UT, `/routes` returns 3 routes (or a correct `fewer_routes`
    notice) with pairwise overlap < 90%, and p50 latency ≤ 3 s across the five (NFR-P3,
    server side); no search takes longer than the 4.5 s grace cap plus processing.
    Record the results table in the PR notes.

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
