# STORY-14 — Search flow: data hooks, progress and cancellation

| | |
|---|---|
| Branch | `story/STORY-14-search-flow` |
| Depends on | STORY-10, STORY-13 |
| External prerequisites | None for AC 1–8 (MSW + exported API fixtures). AC 9 needs `TOMTOM_API_KEY` and `GEOAPIFY_API_KEY` on the deployed app. |
| PRD | FR-04 (interval sent), FR-05 (submit, latest wins), FR-23 (stages), FR-24 (client mapping, one banner), NFR-P3, NFR-P4, §4.2 S3 |
| ARCHITECTURE | §1.1, §3 (contracts), §5.1 (TanStack Query, Zod), §5.2 (queries), ADR-04 |
| rule.md | §9 (Zod at the boundary, hooks own fetching), §10 |

## Goal

Wire submit → `/routes` → (`/assessments` ∥ `/heatmap`) with cancellation and stage-labelled
progress, so later UI stories consume validated, typed data from hooks.

## Scope

**In**
- `src/api/schemas.ts` (Zod v4) for every endpoint and the error shape; types via `z.infer`.
  (The places schema already exists from STORY-13.)
- Hooks `useRoutes`, `useAssessment`, `useHeatmap` with query keys per ARCHITECTURE §5.2,
  `AbortSignal`, retries off for 4xx, the browser-held route set sent back unchanged.
- Search controller: submit, cancel in-flight on new submit, only the latest result rendered.
  Load, interval and departure are read at submit; editing them later changes nothing until the
  next submit.
- `SearchProgress`: "Finding routes" → "Checking weather at N checkpoints" → "Scoring routes";
  skeleton card placeholders exposed for STORY-16.
- Route lines available to the map before assessments resolve (consumed by STORY-15).
- Error mapping: API `code` → one user message, rendered by STORY-16's single banner.
- Heatmap 503 (no node at all): one automatic retry after `retry_after_s`, with the wait shown
  in the same banner.

**Out (Won't, this release: PRD §1.6)**
- The stale-inputs state, re-scoring on load or interval change, the "Still working" slow
  notice and offline detection.
- Rendering routes, cards, banners (STORY-15/16).

## Acceptance criteria

Vitest + MSW with the exported fixtures, fake timers.

1. Every fixture in `src/test/fixtures/api/` parses with the Zod schemas; a fixture with
   `level: "PURPLE"` is rejected and surfaces a typed error, not a crash.
2. Submit issues `/routes` once; after it resolves, `/assessments` and `/heatmap` start in
   parallel with the route set byte-identical to the `/routes` response routes.
3. With `/assessments` delayed 3 s, the route data is available ≥ 2 s before assessment data
   (FR-23 AC), and the stage label passes through all three stages in order.
4. Two quick submits: the first request's signal is aborted; only the second result is exposed.
5. Editing any input after results changes no request and no result until the next submit; the
   next submit sends the new interval and load.
6. Heatmap 503 with `retry_after_s: 2` → message shown, exactly one automatic retry after 2 s.
7. Each API error code (`invalid_input`, `same_place`, `no_route`, `upstream_timeout`,
   `upstream_unavailable`, `upstream_quota_exhausted`, `rate_limited`,
   `search_deadline_exceeded`, `internal_error`) maps to the FR-24 message; inputs are kept.
8. No `any` in `src/api` (lint), and components do not call `fetch` directly (grep test).
9. **Live (once keys exist):** on the deployed app, Dallas → Denver, 25 mi, cold: route lines
   data ≤ 3 s p50 and full results ≤ 6 s p50 over 5 runs (NFR-P3/P4). Numbers recorded in the
   PR notes.

## Design acceptance

- States: S3 loading (all three stage labels), heatmap-waiting message, error banner text.
- Breakpoints: progress readable at 360 px inside the sheet peek.
- Accessibility: stage changes announced politely; `aria-busy` on the results region.
- Motion: stage transitions without layout shift; indeterminate progress disabled under
  reduced motion.
- The design director judges: progressive feedback feels fast and honest, wording. Score
  ≥ 97/100.

## Performance checks

- AC 3; AC 9 live budgets.

## Tests the engineer must add

- Vitest: schemas, each hook (loading/error/success/abort), submit-time inputs, error mapping.

## Dependencies

STORY-10 (all fixtures incl. heatmap), STORY-13 (form state). External: keys for AC 9 only.

## Definition of done

rule.md §13: AC met (AC 9 pending until keys exist); tests and rule.md §12 checks pass; QA
≥ 97/100; design director ≥ 97/100; rules check clean; README describes the request flow;
`story/STORY-14-search-flow` merged with `--ff-only`, `main` pushed. Commits use
`Refs: STORY-14`.
