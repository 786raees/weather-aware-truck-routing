# STORY-14 — Search flow: data hooks, progressive loading, stale and re-score

| | |
|---|---|
| Branch | `story/STORY-14-search-flow` |
| Depends on | STORY-10, STORY-13 |
| External prerequisites | None for AC 1–11 (MSW + exported API fixtures). AC 12 needs `TOMTOM_API_KEY` and `GEOAPIFY_API_KEY` on the deployed app. |
| PRD | FR-04 (re-score), FR-05, FR-12 (re-score on load), FR-23, FR-24 (client handling), NFR-P3, NFR-P5, §4.2 S3 and S9 |
| ARCHITECTURE | §1.1, §3 (contracts), §5.1 (TanStack Query, Zod), §5.2 (queries, stale selector), ADR-04 |
| rule.md | §9 (Zod at the boundary, hooks own fetching), §10 |

## Goal

Wire submit → `/routes` → (`/assessments` ∥ `/heatmap`) with cancellation, stage-labelled
progress, stale detection and automatic re-scoring, so later UI stories consume validated,
typed data from hooks.

## Scope

**In**
- `src/api/schemas.ts` (Zod v4) for every endpoint and the error shape; types via `z.infer`.
- Hooks `useRoutes`, `useAssessment`, `useHeatmap` with query keys per ARCHITECTURE §5.2,
  `AbortSignal`, retries off for 4xx, the browser-held route set sent back unchanged.
- Search controller: submit, cancel in-flight on new submit, only latest result rendered.
- `SearchProgress`: "Finding routes" → "Checking weather at N checkpoints" → "Scoring routes";
  "Still working — weather services are slow" after 10 s; skeleton card placeholders exposed
  for STORY-16.
- Route lines event: routes available to the map before assessments resolve (consumed by
  STORY-15).
- Stale selector: origin/destination/departure changed → `stale` state (S9) with "Inputs
  changed — Update routes"; load/interval changed → dependent queries re-run automatically,
  no `/routes` call.
- Heatmap 503 handling: show "Heatmap waiting on the weather service, retrying in N s" and
  retry once by itself after `retry_after_s`.
- Error mapping table from API `code` → user message (consumed by STORY-16 banners), offline
  detection (`navigator.onLine` + events).

**Out**
- Rendering routes, cards, banners (STORY-15/16).

## Acceptance criteria

Vitest + MSW with the exported fixtures, fake timers.

1. Every fixture in `src/test/fixtures/api/` parses with the Zod schemas; a fixture with
   `level: "PURPLE"` is rejected and surfaces a typed error, not a crash.
2. Submit issues `/routes` once; after it resolves, `/assessments` and `/heatmap` start in
   parallel with the route set byte-identical to the `/routes` response routes.
3. With `/assessments` delayed 3 s, the route data is available ≥ 2 s before assessment data
   (FR-23 AC), and the stage label passes through all three stages in order.
4. A 10 s delay shows the slow notice; it disappears on completion.
5. Two quick submits: the first request's signal is aborted; only the second result is exposed.
6. Changing load after results → `/assessments` and `/heatmap` re-run, `/routes` call count
   unchanged; changing interval → only `/assessments` re-runs; switching load back to the
   previous value is served from the query cache instantly (no request).
7. Changing destination after results → `stale === true`, previous results remain available,
   no request sent until "Update routes".
8. Heatmap 503 with `retry_after_s: 2` → message shown, exactly one automatic retry after 2 s.
9. Each API error code (`invalid_input`, `same_place`, `no_route`, `upstream_timeout`,
   `upstream_unavailable`, `upstream_quota_exhausted`, `rate_limited`,
   `search_deadline_exceeded`, `internal_error`) maps to the FR-24 message; inputs are kept.
10. Offline event disables submit with "You're offline."; online re-enables it.
11. No `any` in `src/api` (lint), and components do not call `fetch` directly (grep test).
12. **Live (once keys exist):** on the deployed app, Dallas → Denver, 25 mi, cold: route lines
    data ≤ 3 s p50 and full results ≤ 6 s p50 over 5 runs (NFR-P3/P4); load change re-score
    ≤ 1 s, interval change ≤ 3 s (NFR-P5). Numbers recorded in the PR notes.

## Design acceptance

- States: S3 loading (all three stage labels, slow notice), S9 stale banner, heatmap-waiting
  message, offline.
- Breakpoints: progress and banners readable at 360 px inside the sheet peek.
- Accessibility: stage changes announced politely; stale and offline banners announced;
  progress has `aria-busy` on the results region.
- Motion: stage transitions without layout shift (CLS 0 for the panel); indeterminate progress
  disabled under reduced motion.
- The design director judges: progressive feedback feels fast and honest, wording, banner
  hierarchy. Score ≥ 97/100.

## Performance checks

- AC 3; AC 12 live budgets.

## Tests the engineer must add

- Vitest: schemas, each hook (loading/error/success/abort), stale selector, re-score keys,
  error mapping, offline.

## Dependencies

STORY-10 (all fixtures incl. heatmap), STORY-13 (form state). External: keys for AC 12 only.

## Definition of done

rule.md §13: AC met (AC 12 pending until keys exist); tests and rule.md §12 checks pass; QA
≥ 97/100; design director ≥ 97/100; rules check clean; README describes the request flow;
`story/STORY-14-search-flow` merged with `--ff-only`, `main` pushed. Commits use
`Refs: STORY-14`.
