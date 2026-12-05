# STORY-18 — Hardening: performance, accessibility, responsive and error sweep

| | |
|---|---|
| Branch | `story/STORY-18-hardening` |
| Depends on | STORY-16, STORY-17 |
| External prerequisites | Live AC 9 needs `TOMTOM_API_KEY`, `GEOAPIFY_API_KEY` and the Hobby plan; everything else runs on fixtures. |
| PRD | NFR-P1–P9 (verification), NFR-R6, §3.3, §3.4, §3.5, FR-24 (e2e per row), §4.2 S1–S9, S11 |
| ARCHITECTURE | §5.5, §5.6, §6 (E2E, performance, Lighthouse), §7.3 |
| rule.md | §9, §10 (all budgets), §11, §12, §15 |

## Goal

Prove every Must and every non-functional budget end to end across browsers and screen sizes,
and fix what the sweep finds. This is the last story before the submission is
feature-complete; nothing new is added.

## Scope

**In**
- Playwright e2e of the main flow (PRD §4.1 steps 1–9) on Chromium, WebKit and Firefox against
  `vite preview` + fixtures; CI runs Chromium, the other two are run locally and recorded.
- One e2e per FR-24 row and per PRD §4.2 state S1–S9 and S11, each with an axe-core scan.
- Keyboard-only run of the main flow; 360 px run; 200% zoom check; reduced-motion run.
- Final `perf:slider` and Lighthouse runs; bundle report.
- Fixes for any defect found (each fix in its own commit with the defect described).

**Out**
- New features, FR-25 (STORY-19), README completion (STORY-20).

## Acceptance criteria

1. `npm run e2e -- --project=chromium` passes in CI; WebKit and Firefox runs pass locally
   (`npm run e2e -- --project=webkit` / `firefox`), output attached.
2. Every S1–S9 and S11 state has a Playwright test with an axe-core scan reporting 0
   violations at 1440 and 360 px.
3. Every FR-24 row has a passing e2e test (message, inputs kept, retry where applicable).
4. Keyboard-only: complete a search, compare routes, open a checkpoint row, scrub the slider,
   toggle the heatmap — no mouse events (Playwright uses `keyboard` only); no focus trap.
5. 360×800: every Must FR usable (search, cards, table, slider, legend) without horizontal
   page scroll; 200% zoom at 1280 px loses no content.
6. `npm run perf:slider` on the reference laptop: zero long tasks > 50 ms for slider drag,
   play, pan and zoom with `reference` and `long_trip` (10 mi) fixtures; trace attached.
7. `npm run lhci`: desktop Performance ≥ 90 and Accessibility ≥ 95 on S1 and S4 (fixture);
   `npm run check:bundle`: initial ≤ 250 KB gzip.
8. Browser console: no errors or warnings during the full e2e suite (listener fails the test).
9. **Live (once keys and Hobby plan exist):** on the deployed app, NFR-P3/P4 measured for the
   five reference trips (cold and warm) and NFR-R6 cold-start time; results table in the PR and
   README. Any miss gets a defect fix or a documented, orchestrator-approved exception.
10. Rules check (rule.md §15) passes in full on the branch.

## Design acceptance

- All states S1–S11 at 360, 768, 1024, 1280 and 1440 px reviewed side by side for consistency
  (spacing, type, risk encoding, copy tone).
- Reduced motion and keyboard focus reviewed end to end.
- The design director judges the product as a whole against the commercial dispatch bar:
  consistency, polish, no rough edges, no inconsistent copy. Score ≥ 97/100.

## Performance checks

- AC 6, AC 7, AC 9.

## Tests the engineer must add

- Playwright specs per state and per error row; keyboard-only spec; 360 px spec; console-clean
  fixture; cross-browser projects config.

## Dependencies

STORY-16, STORY-17. External: keys and Hobby plan for AC 9 only.

## Definition of done

rule.md §13: AC met (AC 9 pending until keys/plan exist); tests and rule.md §12 checks pass; QA
≥ 97/100; design director ≥ 97/100; rules check clean; README "Performance" and "Browser
support" sections updated with measured numbers; `story/STORY-18-hardening` merged with
`--ff-only`, `main` pushed. Commits use `Refs: STORY-18`.
