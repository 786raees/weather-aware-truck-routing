# STORY-12 — Frontend shell, design tokens and empty state

| | |
|---|---|
| Branch | `story/STORY-12-frontend-shell` |
| Depends on | STORY-11 |
| External prerequisites | None |
| PRD | §3.3, §3.4, §3.5, §4.2 S1 and S11, §4.4, FR-24 (WebGL row), NFR-P7 |
| ARCHITECTURE | §5.3 (AppShell, Panel, MapArea, TimelineBar, LiveRegion), §5.4, §5.5, §5.6 |
| rule.md | §9 (tokens, no `any`), §10 (bundle, Lighthouse), §11 |

## Goal

Build the product frame a dispatcher sees first: the full token system, the three responsive
layouts, the panel, the lazy map with the muted basemap, the live region and the empty state.
It must already look like a commercial product.

## Scope

**In**
- `src/design/tokens.ts` complete: neutrals, accent, risk scale × 6 (incl. UNKNOWN), space,
  radius, font sizes (≤ 4 in panel), shadows, z-index, durations, easings, focus ring;
  `virtual:tokens.css`; self-hosted Inter subset with tabular numerals.
- `tokens.a11y.test.ts`: risk colours ≥ 3:1 against basemap and panel backgrounds; adjacent
  levels separable under protan/deutan/tritan simulation (ΔE threshold); text tokens ≥ 4.5:1.
- `AppShell`: side panel ≥ 1280 px; collapsible overlay panel 768–1279; map on top + bottom
  sheet (scroll-snap, peek height) < 768; `TimelineBar` slot (disabled in S1).
- `MapArea` lazy chunk with OpenFreeMap positron, paint overrides from tokens to desaturate;
  "basemap unavailable" notice (risk R4); `NoWebGLNotice` (S11).
- Empty state S1: one-line value statement, example-trip chip (fills nothing yet; wired in
  STORY-13), slider disabled with hint.
- `LiveRegion` (polite + assertive), skip link, landmarks, panel footnote area with
  attributions (OpenFreeMap/OSM; Geoapify and Open-Meteo/TomTom placeholders shown when used).
- `npm run lhci` with desktop preset asserting Performance ≥ 90, Accessibility ≥ 95; added to
  the CI `e2e` job.

**Out**
- Form fields (STORY-13), results (STORY-15/16), timeline controls (STORY-17).

## Acceptance criteria

1. `npm run typecheck && npm run lint && npm test && npm run build && npm run check:bundle`
   pass; initial JS ≤ 250 KB gzip excluding the map chunk (report printed).
2. Lighthouse on the S1 page, desktop preset, median of 3 runs (`npm run lhci`):
   - **CI (no GPU):** Accessibility ≥ 95 is a hard gate. Performance ≥ 80 is a regression
     guard only: the runner draws the WebGL map with SwiftShader on the CPU, which no real
     user or grader has (README "Lighthouse and the GPU").
   - **Binding:** `npm run lhci` run on a machine **with a GPU** passes Performance ≥ 90 and
     Accessibility ≥ 95. Outside CI the config asserts 0.90 and passes `--enable-gpu`.
     STORY-18 re-checks it against production.
   - Recorded run, 2026-12-07 (UTC 00:50), Windows 11 laptop, Intel(R) Graphics (0x7DD1)
     through ANGLE Direct3D11, Playwright Chromium 159.0.8154.6, Lighthouse benchmark index
     810–922 (the CI runner's is 2092–2525):

     | Run        | Performance | Accessibility | TBT    |
     | ---------- | ----------- | ------------- | ------ |
     | 1          | 0.69        | 1.00          | 960 ms |
     | 2          | 0.68        | 1.00          | 997 ms |
     | 3          | 0.69        | 1.00          | 891 ms |
     | **Median** | **0.69**    | **1.00**      |        |

     **Not met on this laptop.** It is CPU-bound, not GPU-bound: the shell's own JS also
     shows 190–265 ms long tasks here, and an alternating A/B in the same session scored
     0.69–0.74 with the GPU and 0.66–0.72 with SwiftShader. The desktop preset does not
     scale for CPU speed, so the binding check needs a faster machine with a GPU.

3. `tokens.a11y.test.ts` passes; the rule.md §9 grep
   `git grep -nE '#[0-9a-fA-F]{3,8}\b|rgba?\(' -- frontend/src ':!*tokens*'` returns nothing
   (exit 1). The paths go after `--`; before it, git reads `frontend/src` as a revision.
4. Playwright at 1440×900, 1024×768 and 360×800: no horizontal scroll, panel/sheet/overlay
   layouts as specified, map fills the remaining area; screenshots attached.
5. With WebGL disabled (`--disable-gpu --disable-webgl` launch flags), the panel works and the
   map area shows the WebGL notice; no console errors.
6. With the style URL returning 500 (route intercept), the basemap-unavailable notice shows and
   the app does not crash.
7. Keyboard: Tab order skip link → panel → map region → timeline; visible focus ring from the
   token on every focusable element; axe-core reports 0 violations on S1 at all three widths.
8. At 200% browser zoom on 1280 px no content is lost or overlapped.
9. `prefers-reduced-motion: reduce` disables the panel/sheet transitions (computed
   `transition-duration` 0 s).
10. No console errors or warnings during load (Playwright console listener).

## Design acceptance

- States touched: S1 empty, S11 no WebGL, basemap-unavailable, panel collapsed/expanded
  (tablet), bottom-sheet peek/expanded (mobile).
- Breakpoints: 360, 768, 1024, 1280, 1440.
- Accessibility: landmarks, skip link, focus ring, contrast, 44 px targets, 200% zoom.
- Motion: panel and sheet transitions ≤ 200 ms with token easing; none under reduced motion.
- The design director judges: does it read as a calm, dense, professional dispatch console
  (not a template or demo)? Typography scale and tabular numerals, spacing rhythm, neutral
  palette with risk as the only saturated colour, basemap muting, empty-state copy and
  composition, mobile sheet ergonomics. Score ≥ 97/100.

## Performance checks

- AC 1 (bundle), AC 2 (Lighthouse).

## Tests the engineer must add

- Vitest: tokens a11y, AppShell breakpoints (matchMedia mocks), LiveRegion announcements,
  NoWebGL detection.
- Playwright: AC 4–10; axe scan helper reused by later stories.

## Dependencies

STORY-11 (`MapController`, lazy map). External: none.

## Definition of done

rule.md §13: AC met; tests and rule.md §12 checks pass; QA ≥ 97/100; design director ≥ 97/100;
rules check clean; README documents tokens and responsive layout;
`story/STORY-12-frontend-shell` merged with `--ff-only`, `main` pushed. Commits use
`Refs: STORY-12`.

## Scope note (2026-12-07)

The product scope is now the brief only (PRD §1.6). Everything already built here stays. These
review demands are **out of scope**: further polish of the no-WebGL (AC 5) and
basemap-unavailable (AC 6) notices beyond "the app does not crash and the console stays
clean"; further colour-vision tuning of the palette beyond the contrast and "never colour
alone" checks; axe sweeps and the 200% zoom check (AC 7 axe at every width, AC 8) as new
gates. The bundle budget, Lighthouse (Performance guard in CI; the binding run moves to
STORY-18), responsive layouts, keyboard order and a clean console **stay**.
