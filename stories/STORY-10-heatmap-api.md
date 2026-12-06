# STORY-10 — Heatmap backend (`/heatmap`)

| | |
|---|---|
| Branch | `story/STORY-10-heatmap-api` |
| Depends on | STORY-09 |
| External prerequisites | None (recorded Open-Meteo fixtures for lattice nodes). |
| PRD | FR-19 (data), FR-20 (49 departure-anchored hours), FR-24 (heatmap quota row), NFR-P4, NFR-P8, NFR-R5, A-06, A-11 |
| ARCHITECTURE | §2.2 `lattice.py`, §3.5, §4.1, §4.2, §4.3, ADR-07 |
| rule.md | §7 (classification by the domain only), §8, §10 (data fetched once per search) |

## Goal

Return the corridor and 49 departure-anchored hours × 4 layers of classified risk (plus raw
values) for every lattice node in the corridor, compactly encoded, so the browser can render
and scrub the heatmap without further requests.

## Scope

**In**
- `services/heatmap.py`: corridor = union of 30 mi buffers around shown routes (EPSG:5070 via
  `pyproj`, `shapely`, simplified 0.5 mi); lattice nodes intersecting it; `HEATMAP_MAX_NODES =
  400`, steps 0.5° → 1.0° → 2.0° chosen by node count and quota room, partial `200` past
  2.0° (review round 1, ruling Q); `get_series(priority="heatmap")` (70% quota threshold,
  leaving the same search's checkpoint calls free); for offsets 0…48 h: slot containing `departure + offset`; classify each node with
  the user's load for layers `overall, wind, rain, snow` using the STORY-03 functions only.
- Encoding per ARCHITECTURE §3.5: `nodes` Uint16 LE, `levels` Uint8 `[4][49][N]` (5 = UNKNOWN),
  `values` Int16 LE `[4][49][N]` (wind, gust ×10; rain ×1000; snow ×100; −32768 missing), base64.
- `POST /api/v1/heatmap` with the shared route-set validator; quota refusal → 503
  `upstream_quota_exhausted` with `retry_after_s`.
- `export_api_fixtures` extended with the `heatmap` response for every fixture scenario.

**Out**
- Rendering (STORY-11, STORY-17).

## Acceptance criteria

`cd backend && uv run pytest tests/services/test_heatmap.py tests/api/test_heatmap.py -q`.

1. Reference fixture → `hours` has 49 entries, `offset_h` 0…48; with departure 08:15 CT,
   `hours[6].slot_start` is 14:00 CT; departure 11:15 shifts every `slot_start` by +3 h.
2. Node with fixture wind 47 mph: overall level NO_TRAVEL at `load_lb=42000`, SEVERE at 20,000;
   the wind layer matches; rain/snow layers reflect their own variable only.
3. Decoding `levels`/`values` in the test (numpy or struct) reproduces the classified levels and
   raw values (wind 47.2 → 472) exactly; missing values are −32768 and level 5.
4. Corridor: a node whose cell lies more than 30 mi from every route is not returned; a node
   whose cell touches the 30 mi corridor is returned. Tested for east–west and north–south
   routes, including a node 44.9 mi north of an east–west route (its cell reaches 27.6 mi,
   so it is returned). *(Amended in review round 1: the earlier wording, "a node 45 mi from
   every route is not returned", contradicted the cell rule.)*
5. 1,000 mi reference trip → ≤ 300 nodes at 0.5°; a synthetic 1,500 mi zig-zag exceeding 400
   nodes switches to 1.0° and reports it. *(Cap 450 → 400 in review round 1, ruling Q.)*
6. Payload: reference response ≤ 150 KB gzip; 400-node case ≤ 500 KB gzip (NFR-P8), measured in
   the test with `gzip.compress`.
7. Quota guard at 75% of the minute window → 503 `upstream_quota_exhausted` with
   `Retry-After`; the same state still lets `/assessments` proceed (priority).
8. Partial weather failure → 200 with `coverage.unknown_nodes` > 0 and level 5 for those nodes;
   never coloured as LOW.
9. No threshold literal outside `thresholds.py` (rule.md §15 grep); heatmap uses
   `classify_wind/rain/snow`.
10. Classification + encoding for 260 nodes × 49 × 4 completes in < 300 ms on the CI runner.
11. `export_api_fixtures --check` passes with heatmap included.

## Design acceptance

n/a: no UI.

## Performance checks

- AC 6 (payload), AC 10 (CPU), NFR-P4 cold budget recorded with recorded-latency fakes.

## Tests the engineer must add

- `tests/services/test_heatmap.py`, `tests/api/test_heatmap.py`, decoder helper used by tests.

## Dependencies

STORY-09 (route-set validator, fixture exporter, assessment priority).

## Definition of done

rule.md §13: AC met; tests and rule.md §12 checks pass; QA ≥ 97/100; design director: n/a (no
UI); rules check clean; README documents lattice, corridor, encoding and the cold-search
budget (NFR-R5); `story/STORY-10-heatmap-api` merged with `--ff-only`, `main` pushed. Commits
use `Refs: STORY-10`.
