# STORY-03 — Domain: risk classification

| | |
|---|---|
| Status | Done — merged to main in d1f99bb |
| Branch | `story/STORY-03-domain-risk` |
| Depends on | STORY-01 |
| External prerequisites | None |
| PRD | FR-10, FR-11 (partial-data rule), FR-04 (interval constants), A-01, A-02, A-04, A-15 |
| ARCHITECTURE | §2.2 `thresholds.py`, `risk.py`, `classify.py`, `units.py` |
| rule.md | §6 (units, types), §7 (all), §12, §15 threshold grep |

## Goal

Encode the brief's thresholds and load rules once and classify a weather sample into a risk
level exactly per rule.md §7. No user-visible UI; this is the logic every risk colour comes
from.

## Scope

**In**
- `thresholds.py`: every brief number as a named `Final` constant; `CHECKPOINT_INTERVALS_MI`,
  `DEFAULT_INTERVAL_MI`, `CORRIDOR_HALF_WIDTH_MI = 30`, `LOW_CONFIDENCE_UNKNOWN_SHARE = 0.10`,
  `TRUCK_GROSS_LB = 80_000`, load bounds (0–80,000).
- `risk.py`: `RiskLevel(IntEnum)` `LOW=0 … NO_TRAVEL=4` (value = A-15 score);
  `Classification` frozen dataclass with `level: RiskLevel | None`, per-variable levels,
  `drivers`, `load_escalated`, `unknown_reason`.
- `classify.py`: `classify_wind(mph, load_lb)`, `classify_rain(in_hr)`,
  `classify_snow(in_hr)`, `classify(sample, load_lb)` (max-of), partial-data rule (FR-11).
- `units.py`: named conversion constants (m→mi, kg↔lb).
- Driver records: which variable(s) set the level and whether a load rule escalated it.

**Out**
- Display text formatting (STORY-05 `explain.py` / API serializers), weather fetching.

## Acceptance criteria

All via `cd backend && uv run pytest tests/domain/test_classify.py -q`; parametrized tests.

1. Wind, load 0 lb: 24.9 → LOW; 25 → MODERATE; 34.9 → MODERATE; 35 → HIGH; 44.9 → HIGH;
   45 → SEVERE; 54.9 → SEVERE; 55 → NO_TRAVEL.
2. Rain (in/hr): 0.099 → LOW; 0.10 → MODERATE; 0.25 → HIGH; 0.50 → SEVERE; 1.00 → SEVERE;
   1.01 → NO_TRAVEL.
3. Snow (in/hr): 0.49 → LOW; 0.5 → MODERATE; 1.0 → HIGH; 2.0 → SEVERE; 3.0 → SEVERE;
   3.01 → NO_TRAVEL.
4. Load rules: 45 mph + 30,000 lb → SEVERE; 45 mph + 30,001 → NO_TRAVEL (escalated);
   54.9 + 30,000 → SEVERE; 54.9 + 30,001 → NO_TRAVEL; 35 + 40,000 → HIGH; 35 + 40,001 →
   SEVERE (escalated); 44.9 + 40,000 → HIGH; 44.9 + 40,001 → SEVERE; 55 mph at 0, 30,000 and
   80,000 lb → NO_TRAVEL with `load_escalated == False`; 45 + 40,001 → NO_TRAVEL;
   34.9 + 80,000 → MODERATE (no escalation).
5. Max-of: wind 20 mph, rain 0.30, snow 0.6 → HIGH with driver `rain`; equal levels list
   every contributing variable as a driver.
6. Partial data: wind `None`, rain 1.01 → NO_TRAVEL; wind `None`, rain 0.50, snow 0 →
   level `None` (UNKNOWN) with `unknown_reason == "forecast_unavailable"`; all `None` → UNKNOWN.
7. `uv run mypy truckwx/domain` passes (strict); `uv run pytest --cov` reports 100% branch
   coverage for `thresholds.py`, `risk.py`, `classify.py`, `units.py`.
8. `git grep -nE '\b(25|35|45|55|30000|30_000|40000|40_000)\b' backend/truckwx` matches only
   `truckwx/domain/thresholds.py` (tests are reviewed and allowed).
9. `tests/domain/test_purity.py`: no module under `truckwx/domain` imports `django`, `httpx`,
   `requests` or calls `datetime.now`/`date.today`.

## Design acceptance

n/a: no UI.

## Performance checks

None (pure functions; heatmap volume is checked in STORY-10).

## Tests the engineer must add

- `tests/domain/test_classify.py` (AC 1–6), `tests/domain/test_purity.py` (AC 9),
  `tests/domain/test_units.py`.

## Dependencies

STORY-01.

## Definition of done

rule.md §13: AC met; tests added and every rule.md §12 check passes; QA ≥ 97/100; design
director: n/a (no UI); rules check clean; README "Risk rules" section documents the boundary
convention by referencing rule.md §7 and the partial-data rule;
`story/STORY-03-domain-risk` merged with `--ff-only`, `main` pushed. Commits use
`Refs: STORY-03`.
