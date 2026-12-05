# STORY-17 — Timeline slider, truck marker, heatmap integration and legend

| | |
|---|---|
| Branch | `story/STORY-17-timeline-heatmap` |
| Depends on | STORY-11, STORY-15 |
| External prerequisites | None (fixtures) |
| PRD | FR-19, FR-20, FR-21, NFR-P1, NFR-P2, §4.3 bottom bar, §3.3, A-06 |
| ARCHITECTURE | §4.4 (custom layer, truck marker, hover), §5.2 (`useView`), §5.3 (`TimelineBar`, `Legend`, `HeatTooltip`) |
| rule.md | §10 (no network on slider, rAF throttle, layers once, budgets), §11 (slider keys, reduced motion, not colour-only) |

## Goal

Let the user scrub 0–48 h after departure and watch corridor weather and the truck's position
move together at 60 fps, with a legend that explains every colour on screen.

## Scope

**In**
- `ForecastSlider` (React Aria Slider): 0 = departure, 48 = departure + 48 h, 1 h steps,
  default 0; arrival tick for the selected route; "Arrival +N h →" end marker for trips longer
  than 48 h of driving with the note that the heatmap does not cover later checkpoints;
  keyboard ←/→ 1 h, PgUp/PgDn 6 h, Home/End.
- `TimeLabel`: "Tue 3 PM CT · +14 h after departure" (`hours[i].slot_start` semantics from the
  API; the label shows departure + offset).
- `PlayButton` (Should): 1 h every 0.5 s, stops at +48 h, pause/resume, stops on user input.
- Slider input → store `sliderHour` throttled to `requestAnimationFrame` → `HeatmapLayer.setHour`
  and truck marker `setLngLat`, outside React.
- Truck marker: binary search on `cum_s`, "Departing" at 0 (origin), moving between, "Arrived"
  at the destination at/after `duration_s`.
- `HeatVariableSelect` (Overall default, Wind, Rain, Snow) and `HeatToggle`.
- `HeatTooltip`: hover (desktop) / tap (touch) shows raw value + level at that point; single DOM
  node updated via ref, throttled to one per frame.
- `Legend`: each level with colour, shape and name, UNKNOWN and "no data" hatch, current
  heatmap variable; collapsible, state in `sessionStorage`.
- Heatmap data from `useHeatmap` → worker → `HeatmapLayer.setData` once per response.

**Out**
- FR-25 scenario label (STORY-19), full perf/a11y sweep (STORY-18).

## Acceptance criteria

1. Reference fixture: slider has 49 positions, starts at 0, label "+0 h after departure" with
   the departure's absolute time and zone; truck marker at the origin labelled "Departing".
2. Keyboard: → moves +1 h, PgUp +6 h, End to 48, Home to 0; each change updates the label and
   the heatmap (uniform spy) and announces the value (`aria-valuetext` = label text).
3. Dragging 0→48→0 and playing to the end produce **zero** network requests (Playwright request
   log) and zero `addLayer`/`removeLayer` calls.
4. For a 9 h trip, the arrival tick is at +9 h; at +9 h and every later position the truck
   marker is at the destination labelled "Arrived"; at +4 h it lies on the selected route
   (distance to the polyline < 0.1 mi) at the interpolated `cum_s` position.
5. `long_trip` fixture (> 48 h driving): end marker "Arrival +N h →" shown with the coverage
   note; at +48 h the truck is on the route, not at the destination; checkpoints beyond +48 h
   still show their risk in the table and on the map.
6. Changing the selected route moves the truck marker to that route at the same slider time and
   moves the arrival tick.
7. Variable switch and layer toggle: no network request; legend shows the current variable.
8. Hover tooltip over the 47 mph fixture node at the matching hour shows "Wind 47.2 mph —
   No Travel" (with 42,000 lb load); over a no-data cell shows "No data".
9. Every colour visible on the map has a legend entry with a text name (FR-21 AC; test compares
   rendered map/legend token set).
10. Play: advances 1 h per 0.5 s, stops at 48, any key or drag stops playback. Under reduced
    motion play still works but each hour change is instant (`uMix` = 1, no cross-fade).
11. `npm run perf:slider` (reference laptop): no long task > 50 ms during drag, play, pan and
    zoom with the reference and 450-node fixtures; slider change visible within one frame
    (performance marks ≤ 16.7 ms). Trace attached to the PR.
12. axe-core: 0 violations on S4 with the timeline at 1440 and 360 px; slider has an accessible
    name "Forecast time after departure".

## Design acceptance

- States: heatmap on/off, each variable, before/after arrival, long trip end marker, playing,
  legend collapsed/expanded, tooltip, no-data areas, S1 disabled timeline.
- Breakpoints: 1440 (full-width bar under the map), 1024, 360 (bar pinned above the sheet;
  controls collapse into an overflow menu while the slider keeps ≥ 44 px thumb).
- Accessibility: slider keys and value text, legend text names, tooltip not the only way to get
  values (table carries them), focus visible on all controls.
- Motion: 150 ms heatmap cross-fade; truck marker moves without easing lag; none under reduced
  motion.
- The design director judges: timeline bar composition and labelling, tick clarity, truck
  marker design, legend design and placement, tooltip polish, the feel of scrubbing and play
  (must feel instant and fluid). Score ≥ 97/100.

## Performance checks

- AC 3, AC 11 (rule.md §10 budgets).

## Tests the engineer must add

- Vitest: slider ↔ store, rAF throttle, truck interpolation (`cum_s` binary search), label
  formatting across DST, legend, tooltip lookup.
- Playwright: AC 1–10, 12; perf run AC 11.

## Dependencies

STORY-11 (layer), STORY-15 (map results, selection).

## Definition of done

rule.md §13: AC met; tests and rule.md §12 checks pass; QA ≥ 97/100; design director ≥ 97/100;
rules check clean; README documents the slider anchoring decision (A-06);
`story/STORY-17-timeline-heatmap` merged with `--ff-only`, `main` pushed. Commits use
`Refs: STORY-17`.
