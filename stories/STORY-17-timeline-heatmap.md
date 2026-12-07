# STORY-17 — Timeline slider, heatmap integration and legend

| | |
|---|---|
| Branch | `story/STORY-17-timeline-heatmap` |
| Depends on | STORY-11, STORY-15 |
| External prerequisites | None (fixtures) |
| PRD | FR-19, FR-20, FR-21, NFR-P1, NFR-P2, §4.3 bottom bar, A-06 |
| ARCHITECTURE | §4.4 (custom layer), §5.2 (`useView`), §5.3 (`TimelineBar`, `Legend`) |
| rule.md | §10 (no network on slider, rAF throttle, layers once, budgets), §11 (slider keys, not colour-only) |

## Goal

Let the user scrub 0–48 h after departure and watch the corridor weather change at 60 fps,
with a legend that explains every colour on screen.

## Scope

**In**
- Enable STORY-12's `TimelineBar`: `ForecastSlider` (React Aria Slider) with 0 = departure,
  48 = departure + 48 h, 1 h steps, default 0; keyboard ←/→ 1 h, PgUp/PgDn 6 h, Home/End.
- `TimeLabel`: "Tue 3 PM CT · +14 h after departure" (`hours[i].slot_start` semantics from the
  API; the label shows departure + offset); `aria-valuetext` carries the same text.
- Slider input → store `sliderHour` throttled to `requestAnimationFrame` →
  `HeatmapLayer.setHour`, outside React.
- `HeatToggle` → `HeatmapLayer.setVisible` (the layer already supports it).
- Heatmap data from `useHeatmap` → worker → `HeatmapLayer.setData` once per response. The
  heatmap shows Overall; the layer keeps its `setVariable` and hover lookup from STORY-11
  unused by the product UI.
- `Legend`: each level with colour, shape and name, plus UNKNOWN and "no data" hatch, naming the
  Overall variable; a footnote that the heatmap covers 48 h after departure, so later
  checkpoints are not on it.

**Out (Won't, this release: PRD §1.6)**
- Play/pause button, truck marker, arrival tick and "Arrival +N h →" end marker, the
  Wind/Rain/Snow selector, the hover/tap tooltip, collapsing the legend.
- Full perf and a11y sweep (STORY-18).

## Acceptance criteria

1. Reference fixture: slider has 49 positions, starts at 0, label "+0 h after departure" with
   the departure's absolute time and zone.
2. Keyboard: → moves +1 h, PgUp +6 h, End to 48, Home to 0; each change updates the label and
   the heatmap (uniform spy) and announces the value (`aria-valuetext` = label text).
3. Dragging 0→48→0 produces **zero** network requests (Playwright request log) and zero
   `addLayer`/`removeLayer` calls.
4. With departure 08:15, +6 h shows the 14:00–15:00 forecast hour; the label survives a DST
   change in the trip's zone (unit test).
5. Toggling the layer makes no network request and no layer re-create.
6. Every colour visible on the map has a legend entry with a text name (FR-21 AC; test compares
   rendered map/legend token set); the `long_trip` fixture shows the 48 h footnote.
7. `npm run perf:slider` (reference laptop): no long task > 50 ms during drag, pan and zoom
   with the reference and 450-node fixtures; slider change visible within one frame
   (performance marks ≤ 16.7 ms). Trace attached to the PR.
8. The slider has the accessible name "Forecast time after departure"; focus is visible on the
   slider, the toggle and the legend.

## Design acceptance

- States: heatmap on/off, before/after arrival, long-trip footnote, legend, no-data areas, S1
  disabled timeline.
- Breakpoints: 1440 (full-width bar under the map), 1024, 360 (bar pinned above the sheet,
  slider thumb ≥ 44 px).
- Accessibility: slider keys and value text, legend text names, focus visible on all controls.
- Motion: heatmap hour cross-fade already built in STORY-11; none under reduced motion.
- The design director judges: timeline bar composition and labelling, legend design and
  placement, the feel of scrubbing (must feel instant and fluid). Score ≥ 97/100.

## Performance checks

- AC 3, AC 7 (rule.md §10 budgets).

## Tests the engineer must add

- Vitest: slider ↔ store, rAF throttle, label formatting across DST, legend.
- Playwright: AC 1–6, 8; perf run AC 7.

## Dependencies

STORY-11 (layer), STORY-15 (map results, selection).

## Definition of done

rule.md §13: AC met; tests and rule.md §12 checks pass; QA ≥ 97/100; design director ≥ 97/100;
rules check clean; README documents the slider anchoring decision (A-06);
`story/STORY-17-timeline-heatmap` merged with `--ff-only`, `main` pushed. Commits use
`Refs: STORY-17`.
