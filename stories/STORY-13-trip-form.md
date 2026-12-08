# STORY-13 — Trip form: places, departure, load, interval

| | |
|---|---|
| Status | Done — merged to main in 6ade2aa before the round-4 review (user decision) |
| Branch | `story/STORY-13-trip-form` |
| Depends on | STORY-07, STORY-12 |
| External prerequisites | None for AC 1–13 (MSW serves recorded `/places` fixtures). AC 14 needs `GEOAPIFY_API_KEY` on the deployed app. |
| PRD | FR-01, FR-02, FR-03, FR-04, §4.2 S2, §3.3, NFR-P9, A-04, A-05, A-08, A-12 |
| ARCHITECTURE | §2.6, §3.2, §5.1 (React Aria, `@internationalized/date`), §5.2 `useTripForm`, §5.3 TripForm |
| rule.md | §9 (validated responses, hooks for data), §10 (debounce ≥ 250 ms), §11 |

## Goal

A fast, keyboard-friendly trip form that only lets valid, unambiguous input through: resolved
places, a departure instant in the origin's timezone, a cargo weight and a checkpoint interval.

## Scope

**In**
- `PlaceCombobox` ×2 (React Aria ComboBox) with `usePlaces` (TanStack Query, Zod-validated,
  250 ms debounce, ≥ 3 chars, ≤ 5 results), resolved/unresolved state, swap button (Should),
  same-place inline error (< 1 mi haversine), geocoder-failure inline message with retry.
- `DepartureField`: date + time + zone label + "Now"; default now rounded up to next 15 min;
  zone = origin's `timezone` (browser zone before an origin, with label); wall-clock kept on
  zone change with a one-line note; range now − 15 min … now + 48 h; DST gap error
  ("This time does not exist in Central Time on that date"); fall-back → first occurrence;
  produces ISO 8601 with offset.
- `LoadWeightField`: label "Load weight (cargo)", suffix lb, helper "Cargo only, not gross
  vehicle weight.", accepts "42,000"/"42000", integers 0–80,000 only.
- `IntervalSegmented`: 10/25/50, default 25.
- `SubmitButton` with disabled reason; Enter submits when valid; example-trip chip fills a
  sample trip (Dallas, TX → Denver, CO, 42,000 lb).
- Error text linked by `aria-describedby` and announced via `LiveRegion`.

**Out**
- Submitting a search and results (STORY-14), stale banner (STORY-14).

## Acceptance criteria

Vitest + Testing Library (fake timers, injected clock) unless stated.

1. Typing "da" sends no request; "dal" sends one request 250 ms after the last keystroke;
   typing "dall" quickly sends one request total (debounce).
2. Keyboard: ↓/↑ move the highlight, Enter selects and resolves, Esc closes; the input exposes
   `role="combobox"` with `aria-expanded` and `aria-activedescendant`.
3. Editing one character after selection un-resolves the field; Submit becomes disabled and its
   reason reads "Choose an origin from the list" (or destination).
4. Origin and destination 0.4 mi apart → inline "Origin and destination are the same place".
5. `/places` 503 (MSW) → inline "Place search is unavailable. Try again." with a retry button;
   typed text kept.
6. Departure default: clock 2026-12-08 07:52 America/Chicago → 08:00 CST; "Now" resets to the
   rounded current time.
7. Origin Denver, 08:00 on 2026-12-08 → value `2026-12-08T08:00:00-07:00`; switching the
   origin to Chicago keeps 08:00, label changes to CT, value `…-06:00`, note shown.
8. Departure 49 h ahead or 20 min in the past → inline error stating the allowed window.
9. 2027-03-14 02:30 in America/Chicago → DST gap error; 2026-11-01 01:30 → resolves to the
   first occurrence (`-05:00`).
10. Load: "42,000" and "42000" → 42000; "80001", "-1", "4.5", "" → field error naming the
    bounds 0–80,000 lb, announced via `aria-live`, linked with `aria-describedby`.
11. Interval defaults to 25; arrow keys move between 10/25/50 (radio-group semantics).
12. Example chip fills both places (resolved), keeps the departure default and sets 42,000 lb.
13. Playwright + axe: 0 violations on S2 (invalid form) at 1440 and 360 px; every input has a
    visible `<label>`.
14. **Live (once `GEOAPIFY_API_KEY` exists):** on the deployed app, typing "dall" lists
    "Dallas, TX" within 500 ms p50 after the debounce (NFR-P9), measured over 10 queries.

## Design acceptance

- States: S1 → S2 (each field's error), resolved/unresolved places, suggestions loading,
  no suggestions ("No US places match"), geocoder error, timezone-change note, disabled submit.
- Breakpoints: 1440 (panel), 1024 (overlay), 360 (sheet; fields full width, 44 px targets,
  numeric keyboard for weight via `inputmode="numeric"`).
- Accessibility: combobox and radio-group semantics, error announcements, focus order,
  contrast.
- Motion: suggestion list open/close ≤ 120 ms; none under reduced motion.
- The design director judges: form density and alignment, label/helper/error hierarchy,
  timezone label clarity, suggestion list styling (highlight, secondary region text), the
  disabled-reason pattern, example chip. Score ≥ 97/100.

## Performance checks

- Typing does not cause re-render of the map (React Profiler or render-count test: MapArea
  renders 0 times while typing).

## Tests the engineer must add

- Vitest: AC 1–12 (`usePlaces`, weight parser, departure logic with `@internationalized/date`).
- Playwright: AC 13 (axe), keyboard-only form completion.

## Dependencies

STORY-07 (`/places` contract), STORY-12 (shell, tokens, LiveRegion). External: Geoapify key
for AC 14 only.

## Definition of done

rule.md §13: AC met (AC 14 pending until the key exists); tests and rule.md §12 checks pass;
QA ≥ 97/100; design director ≥ 97/100; rules check clean; README notes timezone handling;
`story/STORY-13-trip-form` merged with `--ff-only`, `main` pushed. Commits use
`Refs: STORY-13`.

## Scope note (2026-12-07)

The product scope is now the brief only (PRD §1.6). Everything already built here stays,
including the swap button, the example-trip chip, the timezone note and the DST rules. These
review demands are **out of scope**: polish of the example-trip chip, the timezone-change note
and the suggestion list's secondary text; the S2 axe scan at a second width (AC 13) as a new
gate. Input correctness (resolved places, departure window and zone, load bounds, interval),
the debounce, the render-count check (MapArea 0 renders while typing) and the live NFR-P9
timing (AC 14) **stay**.
