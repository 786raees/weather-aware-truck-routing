# STORY-11 — Heatmap WebGL2 layer (spike to production quality)

| | |
|---|---|
| Status | Done — merged to main in 90f0fd8 |
| Branch | `story/STORY-11-heatmap-webgl-layer` |
| Depends on | STORY-10 |
| External prerequisites | None (uses committed API fixtures; OpenFreeMap needs no key) |
| PRD | FR-19 (rendering), NFR-P1, NFR-P2, NFR-P8 (decode off main thread), §3.5 (WebGL) |
| ARCHITECTURE | §4.4, §5.1 (map), §5.2 (`MapController`), ADR-06, risk R3 |
| rule.md | §9 (tokens), §10 (layers created once, worker, budgets), §11 (reduced motion) |

## Goal

De-risk the 40% UI/performance grade early: a MapLibre custom WebGL2 layer that renders a
fixture heatmap smoothly and changes hour with one uniform. Delivered behind a small interface
used later by STORY-17; shown on a dev-only harness page.

## Scope

**In**
- `maplibre-gl` pinned, lazy-loaded; minimal `MapController` (create map, sources/layers once).
- Heatmap worker: base64 decode, pack `rows × cols × 49` `RGBA8UI` texture array (R overall,
  G wind, B rain, A snow, 255 = no data), earcut the corridor into Mercator, transfer buffers.
- `HeatmapLayer` (`CustomLayerInterface`): `setData(decoded)`, `setHour(h)`,
  `setVariable(v)`, `setVisible(b)`, `setOpacity(token)`; shader per ARCHITECTURE §4.4 (bilinear
  colour blend, never levels; hatch for UNKNOWN/no data; palette texture from risk tokens);
  150 ms cross-fade with `uMix`, instant under `prefers-reduced-motion`.
- Pure TS lattice math (lat/lon ↔ cell) and hover lookup function.
- Dev harness route `/__dev/heatmap` (excluded from the production build) loading the
  `reference` fixture with a plain range input for hours.
- `npm run perf:slider` implemented (ARCHITECTURE §6): Playwright headed Chrome, long-task
  observer, drags 0→48→0, pans and zooms, writes a trace artifact.

**Out**
- Product timeline bar, legend, tooltips styling (STORY-17); route layers (STORY-15).

## Acceptance criteria

1. `npm test` covers: base64 decoders (Uint8, Uint16 LE, Int16 LE) against the fixture; texture
   packing (spot-check 10 cells/hours vs backend levels); lattice index math round-trips;
   hover lookup returns the node's level and raw value.
2. On `/__dev/heatmap`, the reference corridor renders clipped to the corridor polygon, below a
   placeholder route line and above the basemap.
3. Moving the hour input calls only `setHour` (spy) and `map.triggerRepaint`; no `fetch` and
   no layer add/remove (MapLibre `addLayer`/`removeLayer` spies count 0 after initial load).
4. Switching variable and toggling visibility make no network request and no layer re-create.
5. UNKNOWN/no-data cells show the hatch pattern, never the LOW colour (pixel test: read back a
   pixel over a known no-data cell in a Playwright screenshot and compare to the LOW token).
6. `npm run perf:slider` on the reference laptop: zero long tasks > 50 ms while dragging
   0→48→0, playing at 2 h/s, panning and zooming; trace attached to the PR.
7. Decode runs in the worker: the main thread shows no task > 50 ms when a 450-node fixture
   arrives (trace).
8. With `prefers-reduced-motion: reduce` (Playwright `reducedMotion`), an hour change is
   instant (no intermediate `uMix` frames).
9. No hex/rgb literals outside tokens (rule.md §9 grep); palette texture built from
   `tokens.ts`.
10. The map chunk is lazy: `npm run check:bundle` still passes and reports maplibre in a
    separate chunk.

## Design acceptance

- States: heatmap visible, hidden, variable switched, no-data hatch, reduced motion.
- The design director judges: smoothness of colour transitions between cells (no blockiness
  at zoom 5–8), legibility of route lines above the field, opacity balance against the muted
  basemap, hatch subtlety, cross-fade feel. Harness only; product chrome is judged in STORY-17.
- Score ≥ 97/100.

## Performance checks

- AC 6, AC 7 (rule.md §10 slider long-task limit), AC 10 (bundle).

## Tests the engineer must add

- Vitest: decoders, packing, lattice, hover lookup, palette-from-tokens.
- Playwright: AC 3–5, 8 against the harness; `perf:slider` script.

## Dependencies

STORY-10 (fixtures with heatmap). STORY-01 frontend scaffold.

## Definition of done

rule.md §13: AC met; tests and rule.md §12 checks pass; QA ≥ 97/100; design director ≥ 97/100;
rules check clean; README notes the custom layer decision (ADR-06) and how to run
`perf:slider`; `story/STORY-11-heatmap-webgl-layer` merged with `--ff-only`, `main` pushed.
Commits use `Refs: STORY-11`.

## Scope note (2026-12-07)

The product scope is now the brief only (PRD §1.6). Everything already built here stays,
including `setVariable`, the hover lookup and the harness's play loop; the product UI around
them is cut in STORY-17. These review demands are **out of scope**: more work on variable
switching (AC 4's variable part), the hover lookup (AC 1's hover part), and the play segment
of `perf:slider` (AC 6) as a gate; design-director polish on cross-fade feel and hatch
subtlety beyond "no-data is never the Low colour". The performance and smoothness criteria
(AC 3, 5, 6 drag/pan/zoom, 7, 8, 10) **stay**.
