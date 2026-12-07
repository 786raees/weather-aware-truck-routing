# STORY-18 — Hardening: performance, main flow and responsive basics

| | |
|---|---|
| Branch | `story/STORY-18-hardening` |
| Depends on | STORY-16, STORY-17 |
| External prerequisites | Live AC 8 needs `TOMTOM_API_KEY`, `GEOAPIFY_API_KEY` and the Hobby plan; everything else runs on fixtures. |
| PRD | NFR-P1–P4, NFR-P7–P9 (verification), NFR-R6, §3.4 (basics), FR-24 (banner), §4.1 |
| ARCHITECTURE | §5.5, §5.6, §6 (E2E, performance, Lighthouse), §7.3 |
| rule.md | §9, §10 (all budgets), §11 (keyboard, console), §12, §15 |

## Goal

Prove the main flow works end to end and that the map, heatmap and slider are smooth, then fix
what the checks find. This is the last story before the submission is feature-complete;
nothing new is added. It is Chromium only.

## Scope

**In**
- One Playwright e2e of the main flow on Chromium against `vite preview` + fixtures: fill the
  form (or the example chip), find routes, compare cards, select a route, open a checkpoint
  popover, scrub the slider, toggle the heatmap.
- One e2e per message type: the error banner (mocked upstream error, inputs kept, Retry), the
  partial-weather notice and the no-safe-route warning.
- Keyboard-only run of the same flow; a 360 px run; no console errors or warnings.
- Final `perf:slider` and Lighthouse runs; bundle report.
- Fixes for any defect found (each fix in its own commit with the defect described).

**Out (Won't, this release: PRD §1.6)**
- WebKit and Firefox projects, the 200% zoom check, a per-state axe sweep, per-row FR-24 e2e,
  the reduced-motion run.
- New features, README completion (STORY-20).

## Acceptance criteria

1. `npm run e2e` (Chromium) passes in CI, including the main flow and the three message tests.
2. Keyboard-only: complete a search, select a route, scrub the slider, toggle the heatmap — no
   mouse events (Playwright uses `keyboard` only); no focus trap.
3. 360×800 and 1280×800: the main flow works and there is no horizontal page scroll.
4. `npm run perf:slider` on the reference laptop: zero long tasks > 50 ms for slider drag, pan
   and zoom with `reference` and `long_trip` (10 mi) fixtures; trace attached.
5. `npm run lhci`: desktop Performance ≥ 90 and Accessibility ≥ 95 on S1 and S4 (fixture). The
   binding Performance run is on an idle laptop with a GPU (STORY-12 AC 2), recorded here.
   `npm run check:bundle`: initial ≤ 250 KB gzip.
6. Browser console: no errors or warnings during the e2e suite (listener fails the test).
7. Rules check (rule.md §15) passes in full on the branch.
8. **Live (once keys and Hobby plan exist):** on the deployed app, NFR-P3/P4 measured for three
   reference trips (cold and warm) and the first-response time after idle (NFR-R6); results
   table in the PR and README. Any miss gets a defect fix or a documented,
   orchestrator-approved exception.

## Design acceptance

- The main flow at 360, 1024 and 1440 px reviewed for consistency (spacing, type, risk
  encoding, copy tone).
- The design director judges the product as a whole against the commercial dispatch bar:
  consistency, polish, no rough edges. Score ≥ 97/100.

## Performance checks

- AC 4, AC 5, AC 8.

## Tests the engineer must add

- Playwright specs for the main flow, the three messages, keyboard-only and 360 px; a
  console-clean fixture.

## Dependencies

STORY-16, STORY-17. External: keys and Hobby plan for AC 8 only.

## Definition of done

rule.md §13: AC met (AC 8 pending until keys/plan exist); tests and rule.md §12 checks pass; QA
≥ 97/100; design director ≥ 97/100; rules check clean; README "Performance" section updated
with measured numbers; `story/STORY-18-hardening` merged with `--ff-only`, `main` pushed.
Commits use `Refs: STORY-18`.
