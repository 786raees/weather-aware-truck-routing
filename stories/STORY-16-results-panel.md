# STORY-16 — Results panel: verdict, cards, explanation, table and states

| | |
|---|---|
| Branch | `story/STORY-16-results-panel` |
| Depends on | STORY-15 |
| External prerequisites | None (fixtures) |
| PRD | FR-12, FR-13, FR-14, FR-15, FR-18 (cards), FR-22, FR-23 (skeletons), FR-24 (UI), §4.2 S3–S9, §4.3 panel hierarchy, §3.3 |
| ARCHITECTURE | §5.3 (`Verdict`, `RouteCardList`, `Explanation`, `RouteDetail`, `RiskStrip`, `CheckpointTable`, `Banners`), §5.5 |
| rule.md | §9 (loading/empty/error/success states), §11 |

## Goal

Give the dispatcher the decision at a glance and every number behind it: verdict, three
comparable route cards, the "why" explanation, the selected route's risk strip and checkpoint
table, and a designed message for every state.

## Scope

**In**
- `Verdict`: Recommended / Least risk / Withheld, headline, No Travel warning when every route
  has NT miles (assertive announcement), low-confidence badge.
- `RouteCard` ×N in ranked order: letter + roads, duration, distance, arrival (trip tz, plus
  destination local time when different), `RiskBar` (stacked miles per level with numbers),
  average risk, coverage, badges, No Travel stretches list; hover ↔ map highlight; click /
  Enter selects.
- `Explanation`: headline, reasons, coverage reason, basis sentence, "ETAs assume continuous
  driving, no rest breaks or traffic." footnote.
- `RouteDetail`: `RiskStrip` (Should: level along distance; hover highlights the checkpoint on
  the map) and `CheckpointTable` (real `<table>`: mile, ETA, level text + icon, driver,
  wind/gust, rain, snow; row focus highlights marker and pans if off-screen).
- `Banners`: partial data (S6), fewer routes (S7), errors (S8, every FR-24 row), stale (S9),
  offline; skeleton cards during S3.
- Attribution footnotes (TomTom, Geoapify/OSM, Open-Meteo CC BY, OpenFreeMap).

**Out**
- Timeline, heatmap, legend (STORY-17); FR-25 label (STORY-19).

## Acceptance criteria

Vitest + Testing Library for components; Playwright + axe with fixtures for states.

1. Reference fixture: verdict "Recommended: Route B" with the API headline; cards in ranking
   order; every card figure equals the API value (test iterates the fixture).
2. RiskBar segments' widths are proportional to `miles_by_level` (±1 px) and each segment has a
   text label or accessible name with miles and level.
3. `all_no_travel` fixture: top warning "No route is safe to drive at this departure time.",
   no element contains "Recommended", best route labelled "Least risk", warning announced via
   the assertive region, slider hint shown.
4. `withheld` fixture: "Weather unavailable — routes shown by travel time only", cards ordered
   by duration, every table row shows UNKNOWN with reason.
5. `partial` fixture: banner "Weather missing for 3 checkpoints (X mi). Shown as UNKNOWN." with X equal to
   the fixture's `partial_data.unknown_mi`;
   `low_confidence` fixture: badge visible and coverage sentence present.
6. `fewer_routes` fixture: "Only 2 distinct routes exist between these places." and 2 cards.
7. Each FR-24 row (mocked error codes, offline, no WebGL from STORY-12) shows its message,
   keeps inputs and, where applicable, a working Retry button.
8. CheckpointTable: row count = checkpoints of the selected route; arrow/Tab navigation; focusing
   a row highlights the marker and pans to it when off-screen; the row's level is text, not
   colour only.
9. FR-22 AC: with the map `aria-hidden`, a screen-reader pass (Playwright accessibility
   snapshot) exposes every route's summary, the recommendation and every checkpoint's level
   and ETA.
10. Explanation numbers equal card numbers (reuse fixture parser).
11. axe-core: 0 violations for S3, S4, S5, S6, S7, S8, S9 at 1440 and 360 px.
12. Skeleton cards shown during S3 with no layout shift when real cards arrive (CLS < 0.01 in a
    Playwright performance entry check).

## Design acceptance

- States: S3, S4, S5 (single NT route and all-NT), S6, S7, S8 (every error), S9, withheld,
  low confidence.
- Breakpoints: 1440 (panel), 1024 (overlay), 360 (sheet: peek shows the verdict and selected
  route's key numbers; table scrolls horizontally inside its container only).
- Accessibility: table semantics, headings order, announcements, contrast of RiskBar labels,
  44 px targets, focus management on error retry.
- Motion: card selection highlight ≤ 150 ms; no animated number counters; none under reduced
  motion.
- The design director judges: verdict prominence and tone, card comparability (aligned
  figures, tabular numerals), RiskBar clarity, explanation readability, error and warning
  copy, density without clutter, consistency with the map's risk encoding. Score ≥ 97/100.

## Performance checks

- AC 12 (CLS); selecting a card updates map and panel within one frame (reuse STORY-15 mark).

## Tests the engineer must add

- Vitest: every component's loading/empty/error/success; formatters (durations "1 h 05 min",
  times with zone abbreviation, miles 0.1).
- Playwright: AC 3–9, 11, 12.

## Dependencies

STORY-15.

## Definition of done

rule.md §13: AC met; tests and rule.md §12 checks pass; QA ≥ 97/100; design director ≥ 97/100;
rules check clean; `story/STORY-16-results-panel` merged with `--ff-only`, `main` pushed.
Commits use `Refs: STORY-16`.
