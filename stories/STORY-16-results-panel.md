# STORY-16 — Results panel: verdict, route cards, explanation and one banner

| | |
|---|---|
| Branch | `story/STORY-16-results-panel` |
| Depends on | STORY-15 |
| External prerequisites | None (fixtures) |
| PRD | FR-12, FR-13, FR-14, FR-15 (warning and badge), FR-18 (cards), FR-23 (skeletons), FR-24 (one banner), §4.2 S3–S8, §4.3 panel hierarchy |
| ARCHITECTURE | §5.3 (`Verdict`, `RouteCardList`, `Explanation`, `Banners`), §5.5 |
| rule.md | §9 (loading/empty/error/success states), §11 |

## Goal

Give the dispatcher the decision at a glance and the numbers behind it: verdict, three
comparable route cards and the "why" explanation, with one clear banner for errors and one
short notice line when the answer needs a caveat.

## Scope

**In**
- `Verdict`: Recommended / Least risk / Withheld, with the API headline. When no route is
  clear of No Travel, one warning line (assertive announcement) and no "Recommended" label.
- `RouteCard` ×N in ranked order: letter + roads, duration, distance, arrival (origin
  timezone), `RiskBar` (stacked miles per level with numbers), average risk, badges
  (Recommended / Least risk / No Travel); click / Enter selects.
- `Explanation`: headline, reasons, coverage reason, basis sentence (interval and load used),
  "ETAs assume continuous driving, no rest breaks or traffic." footnote.
- One `Notice` line for caveats that change how to read the answer: weather missing for N
  checkpoints (X mi UNKNOWN) and, above 10% UNKNOWN, "low confidence"; weather unavailable
  (recommendation withheld); fewer than 3 routes (with the FR-06 wording).
- One `Banner` for errors: every API error code from STORY-14's mapping, inputs kept, a Retry
  button where retry helps, plus the heatmap-waiting message.
- Skeleton cards while loading (S3).
- Attribution footnotes (TomTom, Geoapify/OSM, Open-Meteo CC BY, OpenFreeMap).

**Out (Won't, this release: PRD §1.6)**
- `RiskStrip`, `CheckpointTable` and their map link; the per-route No Travel stretch list;
  destination-local arrival; card ↔ line hover highlight; dedicated screens or per-state
  designs for S5–S9; the stale and offline banners; the recorded-scenario label.
- Timeline, heatmap, legend (STORY-17).

## Acceptance criteria

Vitest + Testing Library for components; Playwright with fixtures for the states.

1. Reference fixture: verdict "Recommended: Route B" with the API headline; cards in ranking
   order; every card figure equals the API value (test iterates the fixture).
2. RiskBar segments' widths are proportional to `miles_by_level` (±1 px) and each segment has a
   text label or accessible name with miles and level.
3. `all_no_travel` fixture: warning "No route is safe to drive at this departure time.", no
   element contains "Recommended", best route labelled "Least risk", warning announced via the
   assertive region.
4. `withheld` fixture: "Weather unavailable — routes shown by travel time only", cards ordered
   by duration.
5. `partial` fixture: notice "Weather missing for 3 checkpoints (X mi). Shown as UNKNOWN." with
   X equal to the fixture's `partial_data.unknown_mi`; `low_confidence` fixture: the notice also
   says the recommendation is low confidence, and the coverage sentence is present.
6. `fewer_routes` fixture: "Only 2 distinct routes exist between these places." and 2 cards.
7. A mocked error code shows its message in the banner, keeps inputs and, where retry helps,
   a working Retry button; one test per code group (input, no route, upstream, rate limit).
8. Explanation numbers equal card numbers (reuse fixture parser).
9. Skeleton cards shown during S3 with no layout shift when real cards arrive (CLS < 0.01 in a
   Playwright performance entry check).

## Design acceptance

- States: S3, S4, No Travel warning, notice (partial, withheld, fewer routes), error banner.
- Breakpoints: 1440 (panel), 1024 (overlay), 360 (sheet: peek shows the verdict and selected
  route's key numbers).
- Accessibility: headings order, announcements, contrast of RiskBar labels, focus management on
  retry.
- Motion: card selection highlight ≤ 150 ms; no animated number counters; none under reduced
  motion.
- The design director judges: verdict prominence and tone, card comparability (aligned
  figures, tabular numerals), RiskBar clarity, explanation readability, banner and notice
  copy, consistency with the map's risk encoding. Score ≥ 97/100.

## Performance checks

- AC 9 (CLS); selecting a card updates map and panel within one frame (reuse STORY-15 mark).

## Tests the engineer must add

- Vitest: every component's loading/empty/error/success; formatters (durations "1 h 05 min",
  times with zone abbreviation, miles 0.1).
- Playwright: AC 3–7, 9.

## Dependencies

STORY-15.

## Definition of done

rule.md §13: AC met; tests and rule.md §12 checks pass; QA ≥ 97/100; design director ≥ 97/100;
rules check clean; `story/STORY-16-results-panel` merged with `--ff-only`, `main` pushed.
Commits use `Refs: STORY-16`.
