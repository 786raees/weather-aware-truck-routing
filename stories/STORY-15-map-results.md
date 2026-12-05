# STORY-15 — Map results: routes, checkpoints, labels, selection

| | |
|---|---|
| Branch | `story/STORY-15-map-results` |
| Depends on | STORY-14 |
| External prerequisites | None (fixtures) |
| PRD | FR-08 (stretch colouring), FR-10 (detail text), FR-16, FR-17, FR-18 (map labels), NFR-P1, NFR-P2, §4.2 S4, §4.3 map hierarchy |
| ARCHITECTURE | §5.2 (`MapController`, fixed layer set, `store.subscribe`), §5.3 (`MapView`, `CheckpointPopover`) |
| rule.md | §9 (one risk token scale), §10 (layers once, `setData`/paint updates), §11 |

## Goal

Show all routes, every checkpoint and compact route summaries on the map, with the selected
route risk-coloured on top, and make selection and hover instant.

## Scope

**In**
- Fixed layers created once: `route-{A,B,C}-base`, `route-{A,B,C}-risk`, `cp-{A,B,C}` (SDF icon
  per level: colour + shape, hollow "?" for UNKNOWN), `route-labels`
  (`text-allow-overlap: false`), origin/destination markers.
- Route lines drawn as soon as `/routes` resolves (neutral), risk segments after assessment.
- Selection: click line, click marker of a route, or store change; selected route on top
  (`moveLayer`), risk opacity 1, others neutral thinner; hover highlight via feature-state.
- Default selection = recommended route (or least-risk / A when withheld).
- `CheckpointPopover` on hover/focus/click: mile, ETA (trip tz) + elapsed "+5 h 40 min", level
  text + icon, `driver_text`, wind/gust/rain/snow with units, forecast hour used, UNKNOWN
  reason.
- Route labels: letter, duration, worst level.
- Fit to all routes on new results (`fitBounds`, duration 0 under reduced motion).
- Map ↔ store sync outside React (`store.subscribe`).

**Out**
- Panel cards, table (STORY-16), heatmap and truck (STORY-17), legend (STORY-17).

## Acceptance criteria

Playwright against `vite preview` + MSW fixtures, plus Vitest for controller logic.

1. Reference fixture: 3 base lines and 3 labels appear; the recommended route is selected and
   risk-coloured; each risk segment's colour equals the token for its checkpoint level and its
   extent matches the attribution boundaries (controller unit test on generated GeoJSON).
2. Clicking route C's line selects C (store updated, C on top and risk-coloured); spies show
   `addLayer`/`removeLayer` count 0 after initial load across 20 selection changes.
3. Every checkpoint of every route is rendered (feature count = API checkpoint count);
   unselected routes' markers are smaller and muted.
4. Marker level equals the API level for all checkpoints; UNKNOWN shows the "?" icon.
5. Popover for the load-escalated checkpoint shows "Wind 47 mph with 42,000 lb load → No Travel
   (load rule)" (fixture text), the forecast hour range and ETA with elapsed time.
6. Keyboard: setting the store's focused checkpoint (the API the STORY-16 table will call)
   opens the popover for that marker; Esc closes it and returns focus to the element that
   was focused before.
7. Route lines are visible while `/assessments` is still pending (MSW delay 3 s).
8. Labels do not overlap at the fit-to-routes zoom for the reference and `fewer_routes`
   fixtures (screenshot review + `queryRenderedFeatures` count equals route count).
9. Reduced motion: `fitBounds` called with `duration: 0`.
10. Performance: with the `long_trip` fixture at 10 mi (~450+ markers), `npm run perf:slider`
    pan/zoom segment shows no long task > 50 ms; route selection change completes within one
    frame (performance mark delta ≤ 16.7 ms on the reference laptop).
11. Selecting a route does not re-render `Panel` components other than those subscribed to
    `selectedRouteId` (render-count test).

## Design acceptance

- States: S4 results map, routes-only (pending weather), hover, selected, UNKNOWN markers,
  `fewer_routes` (1–2 routes).
- Breakpoints: 1440, 1024, 360 (popover becomes a bottom card on < 768).
- Accessibility: risk never colour-only (shape/glyph + text in popover); popover contrast;
  focus return.
- Motion: camera fit ≤ 600 ms ease; hover/selection transitions ≤ 150 ms; none under reduced
  motion.
- The design director judges: line weights and casing, risk colour legibility on the basemap,
  marker shapes at zoom 4–10, label typography and placement, popover layout and density,
  visual hierarchy per PRD §4.3. Score ≥ 97/100.

## Performance checks

- AC 2, AC 10, AC 11 (rule.md §10).

## Tests the engineer must add

- Vitest: GeoJSON builders (stretches, markers, labels), selection/hover controller logic.
- Playwright: AC 1–9; perf run for AC 10.

## Dependencies

STORY-14.

## Definition of done

rule.md §13: AC met; tests and rule.md §12 checks pass; QA ≥ 97/100; design director ≥ 97/100;
rules check clean; `story/STORY-15-map-results` merged with `--ff-only`, `main` pushed.
Commits use `Refs: STORY-15`.
