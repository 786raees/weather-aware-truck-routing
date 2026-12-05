# STORY-19 — Recorded storm scenario (FR-25, Should)

| | |
|---|---|
| Branch | `story/STORY-19-recorded-scenario` |
| Depends on | STORY-18 (**every Must is done first**; PRD FR-25) |
| External prerequisites | Routing is live on the fixed trip, so the demo needs `TOMTOM_API_KEY`; tests use the hand-built TomTom fixture. |
| PRD | FR-25, §4.2 S10, A-13 |
| ARCHITECTURE | §2.1 `clients/scenario.py`, `scenarios/winter_storm.json`, §3.4 `scenario`, ADR-12 |
| rule.md | §7 (single classifier), §8 (client boundary), §12 |

## Goal

Live weather may be calm on review day. Let a reviewer replay a realistic winter storm on
Denver, CO → Chicago, IL through the exact live pipeline, clearly labelled as not live.

## Scope

**In**
- `scenarios/winter_storm.json`: moving storm (centre track per hour, radius, peak wind, rain,
  snow profiles) with realistic magnitudes; documented source/rationale.
- `clients/scenario.py`: answers Open-Meteo-shaped responses (same schema, units, hourly
  semantics) for any point and hour relative to departure; injected at the weather-client
  boundary when `scenario == "winter_storm"`.
- `/assessments` and `/heatmap` accept `scenario: "winter_storm"`; scenario responses bypass
  the quota guard and the weather cache namespace (separate key prefix).
- UI: "Try a recorded storm" entry in the empty state and the form; persistent "Recorded
  weather — not live" label in the panel (verdict area) and on the map (S10); leaving the
  scenario returns to live mode.

**Out**
- Any branch on `scenario` inside `truckwx/domain` or `services/assessment.py` beyond choosing
  the weather client.

## Acceptance criteria

1. `git grep -n scenario backend/truckwx/domain` returns nothing; in `services/`, `scenario`
   appears only where the weather client is selected (code review + grep).
2. `uv run pytest tests/clients/test_scenario.py`: responses validate against the same parser
   as real Open-Meteo responses (units `mph`/`inch`, hourly arrays, unixtime).
3. Scenario run (hand-built Denver → Chicago TomTom fixture, 25 mi, 42,000 lb): at least one
   SEVERE and one NO_TRAVEL stretch; `recommendation.deciding[0].key == "severe"` for the
   winner versus at least one other route.
4. Same scenario at 20,000 lb produces fewer or equal NO_TRAVEL miles than at 42,000 lb
   (load rules applied by the normal classifier).
5. Scenario requests make 0 Open-Meteo calls and do not touch the quota counters.
6. UI (Playwright): the label "Recorded weather — not live" is visible in the panel and on the
   map whenever scenario results are shown, at 1440 and 360 px; it disappears after a live
   search; axe 0 violations on S10.
7. The heatmap shows the storm moving across the corridor as the slider advances (screenshot
   at +0, +6, +12 h attached).
8. **Live (once `TOMTOM_API_KEY` exists):** on the deployed app, the storm scenario completes in
   ≤ 6 s and shows the same properties as AC 3.

## Design acceptance

- States: S10 (scenario results), entry points (empty state, form), exit back to live.
- Breakpoints: 1440, 1024, 360 (label stays visible in the sheet peek).
- Accessibility: label is text, announced once when scenario results load.
- The design director judges: the label is unmistakable but not alarming, entry point is
  discoverable without cluttering the form, storm visual reads well on the heatmap.
  Score ≥ 97/100.

## Performance checks

- AC 7 scenario scrubbing stays within the STORY-17 perf budget (`perf:slider` with scenario
  fixture).

## Tests the engineer must add

- `tests/clients/test_scenario.py`, `tests/api/test_assessments.py::scenario*`,
  `tests/api/test_heatmap.py::scenario*`; Playwright S10 spec; `export_api_fixtures` adds a
  `scenario` fixture.

## Dependencies

STORY-18 (all Musts complete). External: TomTom key for AC 8.

## Definition of done

rule.md §13: AC met (AC 8 pending until the key exists); tests and rule.md §12 checks pass; QA
≥ 97/100; design director ≥ 97/100; rules check clean; README documents the scenario and its
labelling; `story/STORY-19-recorded-scenario` merged with `--ff-only`, `main` pushed. Commits
use `Refs: STORY-19`.
