# STORY-05 — Domain: route summary, recommendation and explanation

| | |
|---|---|
| Status | Done — merged to main in db54db3 |
| Branch | `story/STORY-05-domain-decision` |
| Depends on | STORY-03, STORY-04 |
| External prerequisites | None |
| PRD | FR-12, FR-13, FR-14, FR-15, A-15, A-16 |
| ARCHITECTURE | §2.2 `summary.py`, `recommend.py`, `explain.py`; risk R5 |
| rule.md | §7 (recommendation order, required recommender tests), §12 |

## Goal

Summarise each route's risk, rank the routes exactly per rule.md §7, and produce the
deterministic "why this route" text. Pure functions; no UI.

## Scope

**In**
- `summary.py`: miles per level (incl. UNKNOWN, sum = L), mile-weighted `avg_risk` over known
  miles (`None` when none known), worst level with first mile and ETA, `coverage`,
  `no_travel_stretches` (runs of adjacent NO_TRAVEL checkpoints: mile range, ETA window,
  causes).
- `recommend.py`: sort key `(avg is None, shown_mi(nt), shown_mi(severe), shown_mi(high),
  avg_key, duration_s, label_index)` with `avg_key = round(avg,2)` or `+inf` when `None` (the
  leading field is PRD A-16, ruled in review round 1; `shown_mi` rounds to 0.1 mi but keeps a
  nonzero amount at least 0.1 mi, review round 3); states `RECOMMENDED`, `LEAST_RISK` (the
  best-ranked route has `shown_mi(nt) > 0`, so a route with No Travel miles is never
  recommended; review round 2), `WITHHELD` (every checkpoint of every route UNKNOWN); every
  ranked or shown value is rounded half up by one helper (review round 2);
  `low_confidence` when any route's shown UNKNOWN percentage is above
  `LOW_CONFIDENCE_UNKNOWN_SHARE` (10.0%; review round 7); deciding key per (winner, other).
- `explain.py`: templates keyed `no_forecast | no_travel | severe | high | avg_risk | duration |
  tie`; no template makes a weather claim about a route with no forecast;
  numbers pre-rounded (miles 0.1, avg 0.01, minutes, times in trip tz passed in); one reason
  per losing route by rank, capped at 3; coverage reason appended and exempt from the cap;
  basis sentence always present; withheld and least-risk wording.

**Out**
- HTTP, serialization (STORY-09), UI rendering (STORY-16).

## Acceptance criteria

All via `cd backend && uv run pytest tests/domain -q`.

1. Summary fixture: 50 mi SEVERE, 100 mi HIGH, 450 mi LOW (L = 600) → `miles_by_level` exactly
   those, `avg_risk == 0.58`, worst SEVERE at its first mile, coverage 1.0.
2. Levels sum to L within 0.1 mi for random checkpoint sets (hypothesis).
3. `avg_risk is None` when every checkpoint is UNKNOWN.
4. Recommender, one fixture per key where all earlier keys tie and this key decides (rule.md
   §7): No Travel miles; Severe miles; High miles; average risk; travel time; full tie keeps
   A/B/C order.
5. Rounding: Severe 37.54 vs 37.46 mi both round to 37.5 → the next key decides; avg 0.584 vs
   0.576 both round to 0.58 → travel time decides.
6. A route with every checkpoint UNKNOWN (avg `None`) ranks **last** whenever any other route
   has known miles, whatever their No Travel/Severe/High miles (A-16, risk R5): route A all
   UNKNOWN, B 50 mi Severe, C 50 mi High → order C, B, A, and the headline makes no weather
   claim about A.
7. States: all three routes have NT miles → `LEAST_RISK`; A all UNKNOWN and B 100% NT →
   `LEAST_RISK` with a headline that never names A ("No route with a forecast is clear of
   No Travel conditions at this departure time. Route B has the least risk of the routes
   with a forecast."); A is named only in its own reason line; a 600.08 mi route whose only No
   Travel checkpoint is the destination (0.04 mi) shows 0.1 mi, loses to a clean slower route
   and is `LEAST_RISK` beside a no-forecast route; every checkpoint UNKNOWN →
   `WITHHELD`; UNKNOWN share exactly 10% or 10.04% (shows 10.0%) → not low confidence;
   10.05% (shows 10.1%) or 10.1% → `low_confidence`.
8. No Travel stretches: checkpoints NT at indices 3, 4 and 7 → two stretches with correct mile
   ranges (using attribution boundaries) and ETA windows.
9. Explanation snapshots (one per deciding key, plus `tie`, `WITHHELD`, `LEAST_RISK`): headline
   names the deciding factor; reasons ≤ 3 excluding coverage; the basis sentence reads
   "Based on 25-mi checkpoints and a 42,000 lb load." for that input.
10. Coverage sentence: winner 18% UNKNOWN, runner-up 2% → reasons include
    "Route B has 18% of miles without forecast (Route A: 2%)." even when 3 other reasons exist;
    winner with the best coverage → no coverage sentence. The sentence prints the
    percentage the card shows (0.1%, a whole one without ".0"); 0% or 100% only when exact:
    winner 0.04%, runner-up 0% → "Route B has 0.1% of miles without forecast
    (Route A: 0%)."; 10.46% vs 9.4% → "10.5% (Route A: 9.4%)". On a tie at the shown
    value it names the higher-ranked route.
11. Every number in explanation text equals the corresponding pre-rounded summary value
    (test parses numbers out of the text and compares).
12. 100% branch coverage and `mypy --strict`; purity test passes.

## Design acceptance

n/a: no UI (wording is reviewed again in STORY-16 by the design director).

## Performance checks

None.

## Tests the engineer must add

- `tests/domain/test_summary.py`, `test_recommend.py`, `test_explain.py` (snapshot files
  committed under `tests/domain/snapshots/`).

## Dependencies

STORY-03, STORY-04.

## Definition of done

rule.md §13: AC met; tests and rule.md §12 checks pass; QA ≥ 97/100; design director: n/a (no
UI); rules check clean; README documents the recommendation order, rounding, UNKNOWN handling
(A-16, R5) and states; `story/STORY-05-domain-decision` merged with `--ff-only`, `main`
pushed. Commits use `Refs: STORY-05`.
