# PRD — Weather-Aware Truck Routing

| | |
|---|---|
| Status | Draft v1 for architecture |
| Owner | Project manager |
| Source | Spotter full-stack assessment brief (not committed), `rule.md` |
| Stack (fixed by brief) | React frontend, Django backend |

Settled engineering and domain rules live in `rule.md`. This document references them and
does not re-decide them. In particular, risk thresholds, load rules, band boundaries and the
recommendation sort order are defined in **rule.md §7** and are not restated here.

Keywords: **Must** = required for submission. **Should** = planned, cut only if it threatens a
Must. **Won't (this release)** = cut on 2026-12-07 to match the brief ("prioritize correctness
and clarity over extra features"); each is listed in §1.6 with its reason. Anything else is in
§1.5 (out of scope). Only unbuilt work was cut: what already exists on `main` or the story
branches stays (§1.6, last list).

---

## 1. Product

### 1.1 Problem

Before a truck leaves, a driver or dispatcher has to choose a route. The fastest route can
cross high wind, heavy rain or snow at the moment the truck gets there, and a heavy load
changes how dangerous wind is. Today that means opening a map, a weather site and a mental
model of the load rules, and guessing where the truck will be at what hour. The tool does that
join for them: three routes, weather at the truck's ETA along each, risk under the stated
rules, and one clear recommendation with the reason.

### 1.2 Users

- **Primary: dispatcher** at a desk planning a load. Desktop, large screen, compares options,
  needs the reasoning to justify the call to the driver.
- **Secondary: truck driver** checking the plan before departure, often on a tablet or phone,
  parked. Needs the verdict and the danger spots fast.

Both are domain experts in trucking, not in meteorology. They read miles, mph, hours and
pounds; they do not want raw model output.

### 1.3 Goals

1. **Correct risk.** Every checkpoint's risk follows rule.md §7 exactly, at the truck's ETA.
2. **Clear decision.** One recommended route with a plain-language reason that matches the
   numbers shown.
3. **Fast, smooth map.** Routes, checkpoints and the corridor heatmap stay at 60 fps while
   panning, zooming and scrubbing the 0–48 h slider.
4. **Honest about uncertainty.** Missing or out-of-range forecasts are shown as UNKNOWN, never
   as safe.
5. **Commercial polish.** It looks and behaves like a shipped dispatch product.

### 1.4 Non-goals (explicitly not built)

- Accounts, login, saved trips, history, sharing.
- Multi-stop trips, waypoints chosen by the user, turn-by-turn navigation, live re-routing.
- Hours-of-service (HOS) breaks, fuel stops, tolls, live traffic in ETAs.
- Guaranteed compliance with truck restrictions (bridge heights, hazmat, weight-restricted
  roads). A truck routing profile is used if the provider has one (§5); compliance is not
  claimed.
- Risk factors other than the brief's wind, rain and snow (ice, fog, visibility, temperature,
  official weather alerts).
- Building a routing engine or weather model.
- Metric units, languages other than US English, dark/light theme switching.
- Native mobile apps.

### 1.5 Nice-to-haves (out of scope for this submission)

Listed so they are not re-proposed mid-build: departure-time optimizer ("leave 4 h later to
avoid Severe"), NWS alert polygons overlay, radar tiles, gust-based risk mode, shareable URL
state, recent searches, PDF/print export, metric toggle, weather-adjusted ETAs, a live hint on
the weight field explaining which load rule applies, dark mode.

### 1.6 Won't (this release)

Cut on 2026-12-07 so that the submission holds what the brief asks for and nothing more. Each
row is **unbuilt** UI or flow; the reason is the same for all: the brief does not ask for it.

| Cut | Where it was | Reason |
|---|---|---|
| Recorded storm scenario | FR-25, S10, A-13 | Not in the brief; a second weather source to build and label. |
| Play/pause button, moving truck marker, arrival tick, "Arrival +N h" end marker | FR-20 | The brief asks for a 0–48 h slider; the label and heatmap carry the time. |
| Variable selector (Wind / Rain / Snow) in the product UI; hover/tap heat tooltip | FR-19 | The brief asks for one heatmap; it shows Overall. |
| Collapsible legend | FR-21 | A static legend explains the colours. |
| Checkpoint table and risk strip | FR-22 | Checkpoints, levels and ETAs are on the map (FR-17); cards carry the summaries. |
| Card ↔ line hover highlight, table ↔ marker link | FR-16, FR-17 | Selection by click is enough. |
| Per-route No Travel stretch list in the panel | FR-15 | The badge, the warning and the explanation locate it. |
| Destination-local arrival time; separate worst-level line on a card | FR-18, FR-12, A-12 | Origin-timezone times only; worst level appears in the explanation and map label. |
| Stale-inputs state; re-scoring shown results when load or interval change | FR-05, FR-04, FR-12 | Inputs apply on the next "Find routes". |
| "Still working" slow notice; offline state | FR-23, FR-24 | Not a requirement of the brief. |
| Dedicated screens for each edge state | FR-24, S5–S9 | One error banner and one short notice line cover them. |
| Re-score timing budget | NFR-P5 | Follows from the cut above. |
| 200% zoom and per-state axe sweeps; Firefox, Safari and Edge testing | §3.3, §3.5 | Chromium only; Lighthouse accessibility and keyboard use still checked. |
| Warm-up script | ARCHITECTURE R1 | Not in the brief; the README documents the cold start. |

**Built before this decision and kept** (the docs still describe them): the `/heatmap` Overall,
Wind, Rain and Snow channels; the heatmap layer's `setVariable`, `setVisible` and hover lookup,
and the harness's play loop; `/assessments` accepting a route set to re-score (a client may use
it later); the `worst`, `no_travel_stretches` and `cum_s` API fields; the `scenario` request
field (a placeholder with no allowed values); the trip form's swap button, example-trip chip,
timezone note and DST rules; the no-WebGL and basemap-unavailable notices; the disabled S1
timeline.

---

## 2. Functional requirements

Each FR is testable by QA in the running app or by an automated test. Domain FRs (FR-07 to
FR-14) are additionally covered by backend unit tests per rule.md §7 and §12.

### Inputs

#### FR-01 Origin and destination with geocoding autocomplete — Must

- Two text fields, "Origin" and "Destination", each with a visible label.
- Suggestions appear after ≥ 3 characters, debounced 250 ms, max 5 results, limited to the
  contiguous United States (A-08).
- Keyboard: ↑/↓ move, Enter selects, Esc closes; the list is an accessible combobox.
- A field is **resolved** only when a suggestion is selected. Editing the text afterwards
  clears the resolved place. Submit is disabled until both fields are resolved; the disabled
  state explains why.
- Origin and destination closer than 1 mile (straight line) → inline error "Origin and
  destination are the same place".
- A "swap" control exchanges origin and destination (Should).
- Geocoder failure → inline message "Place search is unavailable. Try again." with a retry;
  typed text is kept.

**AC:** typing "dall" lists "Dallas, TX" within 500 ms p50 after the debounce; pressing Enter
on a highlighted item resolves the field; changing one character un-resolves it; no secret key
appears in browser network requests (rule.md §5).

#### FR-02 Departure date/time and timezone — Must

- One date and one time control, plus a "Now" shortcut. Default: now, rounded up to the next
  15 minutes.
- The time is interpreted in the **origin's local timezone** (IANA zone derived from the
  origin coordinates). The control shows the zone abbreviation, e.g. "CST". Before an origin
  is chosen, the browser's zone is used and labelled; when the origin is chosen in a different
  zone, the wall-clock value is kept, the label changes and a one-line note says so.
- Allowed range: from now − 15 min to now + 48 h (A-05). Outside it → inline error stating the
  allowed window.
- A local time that does not exist (spring-forward gap) → error "This time does not exist in
  Central Time on that date". An ambiguous local time (fall-back) resolves to the first occurrence.
- The API receives one unambiguous ISO 8601 instant with offset (rule.md §6).

**AC:** with origin Denver, entering 08:00 sends `...T08:00:00-07:00` (or `-06:00` in DST);
switching origin to Chicago keeps 08:00 and changes the label to CT; 49 h ahead is rejected.

#### FR-03 Load weight — Must

- Label "Load weight (cargo)", suffix "lb", required, no default (placeholder "e.g. 42,000").
- Helper text under the field: "Cargo only, not gross vehicle weight." The brief's
  30,000 / 40,000 lb load rules only make sense for cargo (A-04).
- Accepts digits with or without thousands separators. Whole pounds only.
- Bounds: 0 to 80,000 lb inclusive (0 = empty trailer). 80,000 is a **sanity cap** to catch
  typos, not a legal cargo limit. Out of range or non-integer → inline error naming the bounds.
- Validated again server-side; invalid → `400` with field errors (rule.md §6).

**AC:** "42,000" and "42000" both submit 42000; "80001", "-1", "4.5" and "" are rejected with a
field-level message announced to screen readers.

#### FR-04 Checkpoint interval — Must

- Segmented control: 10 / 25 / 50 mi. **Default 25 mi.**
- Decision: the interval is **user-selectable**. The brief lists all three values; a selector
  lets graders and users see each, while 25 mi is the default because at highway speed it
  gives a checkpoint roughly every 25–30 min of driving (finer than the hourly forecast step)
  without the request volume of 10 mi on long trips.
- Available before and after a search. A change applies on the next "Find routes".
  **Won't (this release):** re-scoring the shown results without a new search (the
  `/assessments` API already accepts the route set, so a client could add it).
- The interval in use is shown in the results summary and the recommendation text.

**AC:** switching 25 → 10 and searching again increases the checkpoint count about 2.5×.

#### FR-05 Search submission and cancellation — Must

- "Find routes" submits. Enter in any field submits when the form is valid.
- A new search cancels any in-flight search; only the latest result is shown.
- **Won't (this release):** a stale state. Editing any input after results leaves the shown
  results unchanged until the next search; the footnote names the interval and load they
  used (FR-14).

**AC:** submitting twice quickly shows only the second result.

### Routes, sampling, weather and risk

#### FR-06 Three route options — Must

- The app shows **exactly 3 distinct routes** whenever 3 reasonable routes exist.
- Distinct: no two shown routes share more than 90% of their length. Reasonable: travel time
  ≤ 1.5× the fastest route.
- If the provider returns fewer than 3 distinct alternatives, the backend requests extra
  candidates by forcing a via-point offset to each side of the origin–destination line near
  the midpoint, then de-duplicates and filters by the rules above (max 5 routing requests
  per search, retries included).
- If still fewer than 3, show the 1 or 2 found with a notice that says why. When every
  routing call answered: "Only 2 distinct routes exist between these places." When a call
  was still out at the time limit (ARCHITECTURE ADR-13) or failed, the app cannot know
  that: "Showing the 2 routes found in time; more may exist." Never show a duplicate to
  fill the count.
- Routes are labelled **A, B, C** in ascending travel time; labels are stable when interval or
  weight change. Each route also shows its main road names when the provider supplies them
  ("via I-40 W").
- No drivable route (e.g., destination on an island, or reachable only by ferry) → error
  state "No drivable route between these places" (FR-23).

**AC:** for the five reference trips in the QA plan (e.g., Dallas → Denver, Chicago → Atlanta,
Los Angeles → Phoenix), 3 routes show, pairwise overlap < 90%; a mocked provider returning 1
route yields 3 via the via-point strategy or the "only N" notice.

#### FR-07 ETA along a route — Must

- ETA at any point on a route = departure + cumulative provider travel time to that point,
  using per-segment durations from the provider (not distance ÷ an assumed speed) when
  available.
- Arrival = departure + total route duration.
- ETAs assume continuous driving: no HOS breaks, fuel stops or live traffic (A-09, A-10). The
  results panel states this once in small text.

**AC:** checkpoint ETAs are non-decreasing along a route; the last checkpoint's ETA equals
arrival within 1 minute.

#### FR-08 Checkpoint sampling — Must

- Checkpoints are placed along the route geometry (road distance, not straight line) at mile 0
  (origin), every N miles (N from FR-04, one constant per rule.md §7), and at the destination
  even if the final gap is shorter than N.
- Each checkpoint has: route label, index, mile marker, coordinates, ETA, attributed miles.
- **Mile attribution (A-14):** each checkpoint represents the stretch of road nearest to it,
  i.e., half the gap to the previous checkpoint plus half the gap to the next. Attributed
  miles of a route sum to its length. Defined once in the domain package (rule.md §7).

**AC:** a 612 mi route at 25 mi yields 26 checkpoints (0, 25 … 600, 612); computed length
matches the provider's distance within 0.5%; attributed miles sum to the route length within
0.1 mi.

#### FR-09 Forecast at the truck's ETA — Must

- For each checkpoint, the app uses the hourly forecast at the checkpoint's location for the
  hour that **contains the ETA** (exact alignment with the provider's hourly semantics is an
  architecture detail and is documented in the README).
- Variables used: sustained wind speed (mph), wind gust (mph, display only, A-01), liquid
  precipitation rate (rain, in/hr, A-02), snowfall rate (in/hr).
- The checkpoint records which forecast hour was used; the UI shows it in the checkpoint
  detail.
- Forecast horizon for checkpoints: whatever the provider's hourly forecast covers, at least
  7 days (A-07). With departure ≤ 48 h and trip length limits, this covers every normal ETA;
  an ETA beyond it → UNKNOWN (FR-11).

**AC:** with a fixed forecast fixture, a checkpoint with ETA 14:20 uses the 14:00–15:00 hour;
changing departure by +3 h changes which forecast hour each checkpoint uses.

#### FR-10 Checkpoint risk classification — Must

- Risk levels, thresholds, load rules, boundary convention and "max of wind (after load
  rules), rain and snow" are exactly **rule.md §7**.
- Each checkpoint also records its **driver**: which condition(s) set the level and whether a
  load rule escalated it (e.g., "Wind 47 mph with 42,000 lb load → No Travel (load rule)").
- The frontend never re-classifies; it renders levels from the API (rule.md §7).

**AC:** every boundary case listed in rule.md §7 passes as a parametrized test; in the UI, a
checkpoint whose level came from a load rule says so in its detail.

#### FR-11 UNKNOWN checkpoints — Must

- A checkpoint is **UNKNOWN** when its forecast is unavailable (provider error, timeout,
  missing data) or its ETA is beyond the forecast horizon. The reason is recorded and shown
  ("Forecast unavailable" / "Beyond forecast range").
- If only some variables are missing: if the known variables already give NO_TRAVEL, the level
  is NO_TRAVEL; otherwise UNKNOWN (a missing value could be worse).
- UNKNOWN is never drawn or counted as Low.

**AC:** with the weather client mocked to fail for 3 of 26 points, the search succeeds, those 3
show as UNKNOWN with reason, and the partial-data banner (UX S6) appears.

#### FR-12 Route risk summary — Must

Per route, the API returns and the UI shows:

- Miles per level: No Travel, Severe, High, Moderate, Low, UNKNOWN (sum = route length).
- Average risk: mile-weighted mean over **known** miles on the numeric scale defined next to
  the enum (A-15: LOW 0, MODERATE 1, HIGH 2, SEVERE 3, NO_TRAVEL 4).
- Worst level, with the first place (mile) and time it occurs.
- Weather coverage: % of miles that are not UNKNOWN.
- Distance, duration, departure, arrival.

The API re-scores a given route set with already-fetched weather (no new routing or weather
calls). **Won't (this release):** a UI that re-scores on a load change; the panel shows worst
level only in the explanation and the map label.

**AC:** fixture route with 50 mi Severe, 100 mi High, 450 mi Low shows exactly those numbers and
average risk 0.58 (= (50·3 + 100·2) / 600, rounded to 2 places).

#### FR-13 Recommendation — Must

- Routes are ranked by the lexicographic key in **rule.md §7** (No Travel miles, Severe miles,
  High miles, average risk, travel time). Miles compare after rounding to 0.1 mi and average
  risk after rounding to 0.01, so floating-point noise cannot decide a ranking; full ties keep
  A/B/C order. A nonzero mile amount never shows or compares as zero: below 0.1 mi it counts
  as 0.1 mi, so a route with any No Travel checkpoint ranks behind a clean route.
- UNKNOWN miles are excluded from all keys (A-16). The recommendation is marked **low
  confidence** when any shown route has > 10% UNKNOWN miles, and **withheld** ("Weather
  unavailable — routes shown by travel time only") when every checkpoint is UNKNOWN.
- A route whose average risk is undefined (every checkpoint UNKNOWN, so no known miles)
  **sorts last overall**: after every route with any forecast, whatever their No Travel,
  Severe or High miles, because its zero risky miles are not evidence that it is safe
  (A-16, ARCHITECTURE R5).
- The recommended route is selected by default after each search.

**AC:** one fixture per sort key in which all earlier keys tie and that key decides (rule.md §7
test list); the low-confidence and withheld states each have a fixture; a fixture where
route A is entirely UNKNOWN and routes B and C have known miles ranks A last.

#### FR-14 "Why this route" explanation — Must

- A headline plus up to 3 short reasons, generated **deterministically** from the deciding key
  between the winner and each other route (templates, no LLM).
- It names the deciding factor, the numbers, where and when the danger is on the losing route,
  and the time trade-off. Example: "Route B avoids 38 mi of Severe wind on Route A near mile
  210 (Tue 3:10 PM). It is 22 min longer."
- It states the interval and load used ("Based on 25-mi checkpoints and a 42,000 lb load").
- When the winner is decided only by travel time: "All routes have the same weather risk;
  Route A is fastest."
- **Coverage disclosure:** because UNKNOWN miles are excluded from ranking (FR-13), whenever
  the recommended route has more UNKNOWN miles (as % of its length) than any alternative,
  the explanation always includes a reason saying so plainly, e.g. "Route B has 18% of miles
  without forecast (Route A: 2%)." This reason is never dropped by the 3-reason limit.

**AC:** for each deciding key, a fixture produces a sentence naming that key; every number in
the text equals the number shown in the route cards (snapshot test); a fixture where the
winner has 18% UNKNOWN miles and the runner-up 2% produces the coverage sentence with both
figures, and a fixture where the winner has the best coverage produces none.

#### FR-15 No Travel warning — Must

- Any route with No Travel miles gets a "No Travel" badge. **Won't (this release):** a panel
  list of its stretches (the API still returns `no_travel_stretches`; the explanation and the
  map popovers locate the danger).
- If the **best-ranked** route has any No Travel miles, however few (so every route with a
  forecast has them),
  a top-level warning replaces the normal verdict: "No route is safe to drive at this
  departure time.", or "No route with a forecast is clear of No Travel conditions at this
  departure time." when some route has no forecast. The best-ranked route is labelled
  **"Least risk"**, not "Recommended": a route with No Travel miles is never recommended.
  The slider is suggested as a way to see when conditions change.

**AC:** with a fixture where all 3 routes cross ≥ 55 mph wind, the warning shows, no route is
called "Recommended", and the warning is announced via `aria-live`.

### Map and heatmap

#### FR-16 Routes on the map — Must

- All routes are drawn. The **selected** route is on top and coloured by risk per checkpoint
  stretch (FR-08 attribution). Unselected routes are neutral, thinner and lower contrast, but
  stay clickable.
- Routes are told apart by letter labels on the line, not by hue.
- Selecting a route (click line, click card, or keyboard on card) updates panel and map within
  one frame. **Won't (this release):** hover highlight between card and line.
- Origin and destination markers. On new results the map fits all routes (animated, instant
  under reduced motion).

**AC:** clicking route C's line selects card C and re-colours C by risk; no map layer is
removed or re-added (rule.md §10, verified in code review).

#### FR-17 Checkpoints on the map — Must

- Every checkpoint of every route is shown; the selected route's are full size, others small
  and muted.
- Marker encodes level by colour **and** shape/glyph; UNKNOWN is a hollow/hatched "?" marker.
- Hover, focus or click opens a detail card: mile, ETA (trip timezone + "+5h 40m"), level,
  driver (FR-10), wind/gust/rain/snow values with units, forecast hour used, UNKNOWN reason.

**AC:** at 10-mi interval on a ~1,500 mi trip (~450 markers) panning stays within the rule.md
§10 budget; each marker's level matches the API.

#### FR-18 Route summaries — Must

- **Panel:** one card per route: letter + road names, duration, distance, arrival time, stacked
  bar of miles per level with numbers, average risk, coverage, badges (Recommended / Least risk
  / No Travel / Low confidence). Arrival is in the origin's timezone.
- **Map:** each route has a compact label (letter, duration, worst level) placed where routes
  do not overlap.

**AC:** card figures equal API values; labels do not overlap each other at the fit-to-routes
zoom for the reference trips.

#### FR-19 Corridor weather heatmap — Must

- **Area:** the corridor = everything within 30 mi of any shown route (A-11). Nothing is drawn
  outside it.
- **What it shows:** forecast **risk level** at the slider time (FR-20: departure + offset,
  using the forecast hour that contains that instant, as in FR-09), classified by the backend with
  the same classifier and the user's load (so colours mean exactly what checkpoint colours
  mean). A variable selector switches between **Overall** (default, max of the three),
  **Wind**, **Rain** and **Snow**, each shown as the risk level that variable alone produces.
  One legend and one colour scale for all. The backend returns all four channels and the layer
  can switch between them (built); **Won't (this release):** the selector in the product UI, so
  the heatmap shows Overall.
- **Won't (this release):** the hover/tap tooltip in the product UI (the layer's value lookup
  is built).
- Rendering: smooth, translucent field below routes and markers, above the basemap; on/off
  toggle. Areas without data show a subtle "no data" pattern, not a Low colour.
- Data for all 49 slider positions (departure to departure + 48 h) is fetched once per search
  (rule.md §10).

**AC:** at a grid point whose fixture wind is 47 mph, a 42,000 lb load colours it No Travel
and a 20,000 lb load colours it Severe; toggling the layer causes no network
request; with departure 08:15, slider +6 h shows the 14:00–15:00 forecast hour, and moving
departure 3 h later shifts every slider position's forecast hour by 3 h.

#### FR-20 0–48 h forecast slider — Must

- **Meaning:** the slider is time along the trip, **0 = departure, 48 = departure + 48 h**, in
  1 h steps (49 positions). The heatmap at each position uses the forecast hour that contains
  that instant (A-06). Departure ≤ now + 48 h (A-05), so departure + 48 h is always inside the
  provider's ≥ 7-day forecast (A-07).
- **Default position:** 0 (departure).
- **Won't (this release):** the arrival tick and the truck marker on the selected route.
- Label shows absolute time in the trip timezone and the offset, e.g.
  "Tue 3 PM CT · +14 h after departure".
- Keyboard: ←/→ 1 h, PgUp/PgDn 6 h, Home/End (rule.md §11).
- **Won't (this release):** a Play/pause button (the dev harness has one).
- Moving it makes no network request and updates within one frame.
- **Trips longer than 48 h of driving:** checkpoints with ETA beyond departure + 48 h keep
  their risk (FR-09) and appear on the map, but the heatmap does not cover them; the legend
  footnote says so.

**AC:** dragging end to end produces no network request and no long task > 50 ms; at 0 the
label reads "+0 h after departure"; for a trip of more than 48 h driving the footnote says the
heatmap ends at +48 h.

#### FR-21 Legend — Must

- Shows each level with colour, shape and name, plus UNKNOWN and "no data". **Won't (this
  release):** collapsing it.

**AC:** every colour on the map maps to a legend entry with a text name.

#### FR-22 Checkpoint table (text alternative) — Won't (this release)

Reason: the brief asks for checkpoints, risk levels and ETAs on the map (FR-17) and route
summaries (FR-18); a table and risk strip are extras. Map popovers and route cards carry the
numbers.

### States and errors

#### FR-23 Progressive loading — Must

- Stage-labelled progress: "Finding routes" → "Checking weather at N checkpoints" → "Scoring
  routes". Skeleton route cards while loading.
- Route lines appear on the map as soon as routing completes, before weather finishes (Should;
  architecture decides how).
- **Won't (this release):** the "Still working" notice after 10 s.

**AC:** with weather mocked to take 3 s, route lines are visible ≥ 2 s before the cards fill in.

#### FR-24 Errors — Must

Each error has a specific message, keeps the user's inputs, and offers retry where retry can
help. API error shape per rule.md §6. All rows show their message in one banner (no dedicated
screens).

| Case | User sees |
|---|---|
| Invalid input | Inline field errors (FR-01–FR-03) |
| Request too large (body over 2 MB; the app's own route sets are at most about 1.1 MB, so only a modified client sees it) | "The request body is larger than 2 MB." |
| Geocoder down | Inline under the field, retry |
| No drivable route | "No drivable route between these places." |
| Routing provider failure / timeout | "Route service is unavailable. Try again." + retry |
| Weather fully unavailable | Routes shown, all checkpoints UNKNOWN, recommendation withheld (FR-13) |
| Weather partly unavailable | Partial-data banner, UNKNOWN checkpoints (FR-11) |
| Rate limited (ours or upstream) | "Too many searches. Try again in N s." |
| Browser offline | **Won't (this release)** |
| WebGL unavailable | Panel results work; map area explains the map needs WebGL |

**AC:** each row is reproducible with a mocked client and shows its message; none produces an
unhandled 500 or a blank screen.

#### FR-25 Recorded scenario — Won't (this release)

Reason: not in the brief; it adds a second weather source and its own labelling. The
`scenario` request field stays in the API as a placeholder with no allowed values. Live
weather may be calm on review day, so the walkthrough uses a trip and departure with active
weather and the boundary tests (§6).

---

## 3. Non-functional requirements

Reference hardware: 2020-or-newer laptop, 4 cores, integrated GPU, latest Chrome, 1440×900.
Mobile checks: Chrome DevTools 4× CPU throttle and a mid-range phone.

### 3.1 Performance

| ID | Requirement |
|---|---|
| NFR-P1 | Slider drag, map pan/zoom: 60 fps target; no long task > 50 ms in a Chrome Performance trace (rule.md §10). |
| NFR-P2 | Slider change and route selection visible within 1 frame (≤ 16.7 ms); zero network requests. |
| NFR-P3 | Time to route lines visible (submit → lines drawn), ~1,000 mi trip, 25 mi interval, cold cache: p50 ≤ 3 s, p95 ≤ 6 s. |
| NFR-P4 | Time to full result (risk, recommendation, heatmap ready), same trip, cold cache: p50 ≤ 6 s, p95 ≤ 12 s. Warm weather cache: `/assessments` + `/heatmap` p95 ≤ 1.5 s. A full warm search also includes one uncached routing call (≈ 1–3 s), because routing results are not cached server-side (NFR-R2). |
| NFR-P5 | **Won't (this release)** (re-score timing; there is no UI re-score, §1.6). |
| NFR-P6 | Server hard deadline per search 25 s → `504`, never a hung request. |
| NFR-P7 | Initial JS ≤ 250 KB gzip excluding the lazily loaded map chunk; Lighthouse desktop Performance ≥ 90 (rule.md §10). |
| NFR-P8 | Heatmap payload for a 1,000 mi trip ≤ 500 KB gzip; heatmap computation off the render path (rule.md §10). |
| NFR-P9 | Autocomplete suggestions ≤ 500 ms p50 after the debounce. |

### 3.2 Reliability

| ID | Requirement |
|---|---|
| NFR-R1 | Timeouts, single retry and typed errors exactly per rule.md §8. |
| NFR-R2 | Cache (normalized keys, rule.md §8). TTLs: weather 30 min, geocoding 24 h (or shorter if a provider's terms require). **Routing results are not cached server-side** (TomTom terms forbid shared caching); the browser holds the route set and sends it back for re-scoring. Duplicate points fetched once. |
| NFR-R3 | Partial weather failure degrades to UNKNOWN, never a failed search (FR-11). |
| NFR-R4 | Per-IP limit on our API (e.g., 30 searches / 10 min) → `429` with retry-after, to protect free-tier quotas. Upstream quota exhaustion → `503` with a stable code. |
| NFR-R5 | Free-tier budget per search: ≤ 5 routing requests (retries included), weather fetched in batched/concurrent requests; ≥ 25 fully cold reference searches/day on the free tier (weather is billed per location, ARCHITECTURE §4.1); warm or overlapping searches cost 0 weather calls; an optional `OPEN_METEO_API_KEY` lifts the limits. Geocoding allows ≥ 200 searches/day; routing ≥ 160/day on TomTom's free tier (20,000 requests/month at 4 calls a search: about 166), traded for the NFR-P3 latency bound (ARCHITECTURE ADR-13, amended 2026-12-06); a paid TomTom key lifts it without code changes. |
| NFR-R6 | Hosted app answers the first request after idle within 10 s (no long free-tier cold start during review). |
| NFR-R7 | Health endpoint reports backend up and which upstreams are configured. |

### 3.3 Accessibility

- WCAG 2.1 AA (rule.md §11); Lighthouse Accessibility ≥ 95.
- Route selection, the slider and the heatmap toggle work by keyboard with visible focus. The
  text table (FR-22) is cut.
- Results, warnings and errors announced via `aria-live` ("3 routes found. Route B
  recommended.").
- Risk never by colour alone; palette colourblind-safe (§4.4).
- `prefers-reduced-motion` honoured; touch targets ≥ 44 px. A 200% zoom sweep is cut (§1.6).

### 3.4 Responsiveness

- **≥ 1280 px (primary):** side panel + full-height map + slider bar under the map.
- **768–1279 px:** collapsible panel overlaying the map.
- **360–767 px:** map on top, results in a draggable bottom sheet (peek shows the verdict);
  slider pinned above the sheet. Every Must FR is usable at 360 px.

### 3.5 Browser support

Latest Chrome (Chromium). **Won't (this release):** testing Edge, Firefox and Safari. WebGL
required for the map; without it, FR-24 fallback applies. No console errors or warnings in normal use
(rule.md §9).

### 3.6 Security and privacy

Secret keys only on the backend (rule.md §5); public map-tile tokens must be domain-restricted.
CORS limited to the frontend origin. No user data stored beyond caches; no PII in logs.

---

## 4. UX

### 4.1 Main flow

1. User lands on a map of the US with the trip form in the side panel and an example trip
   chip ("Try: Dallas, TX → Denver, CO").
2. Enters origin and destination via autocomplete (FR-01).
3. Departure defaults to the next 15 minutes in the origin's timezone; user adjusts (FR-02).
4. Enters load weight (FR-03); interval stays at 25 mi unless changed (FR-04).
5. Clicks "Find routes". Progress stages show; route lines appear first (FR-23).
6. Results: verdict at the top of the panel, recommended route selected and risk-coloured on
   the map, heatmap at the departure hour, map fit to all routes.
7. User compares cards, clicks another route to inspect it, opens checkpoint popovers.
8. User scrubs the slider to watch weather move across the corridor.
9. User changes the trip, weight or interval and searches again.

### 4.2 Screen and state inventory

| ID | State | Content |
|---|---|---|
| S1 | Empty | Form, example trip chip, US map, one-line value statement. No heatmap, slider disabled with hint. |
| S2 | Form invalid | Inline field errors, submit disabled with reason. |
| S3 | Loading | Stage label + progress, skeleton cards, route lines as soon as available, cancel by new search. |
| S4 | Results | Verdict, 3 route cards, map with routes/checkpoints/heatmap, slider, legend. |
| S5 | No Travel | S4 plus No Travel badges; if all routes: one warning line and "Least risk" label (FR-15). |
| S6 | Partial data | S4 plus banner "Weather missing for N checkpoints (X mi). Shown as UNKNOWN."; low-confidence badge if > 10%. |
| S7 | Fewer than 3 routes | S4 with the FR-06 notice: "Only N distinct routes exist" or "Showing the N routes found in time; more may exist." |
| S8 | Error | Specific message + retry per FR-24 in one banner; inputs kept; previous results kept if any. |
| S9 | Stale | **Won't (this release)** (FR-05). |
| S10 | Recorded scenario | **Won't (this release)** (FR-25). |
| S11 | No WebGL | Panel works; map area shows explanation. |

### 4.3 Information hierarchy

**Results panel, top to bottom:**
1. Verdict: recommended (or least-risk) route, headline reason, any No Travel / low-confidence
   warning.
2. Route comparison: three cards, same layout, ranked order, recommended first.
3. Footnotes: interval, load, "ETAs assume continuous driving", data sources.

**Map, front to back:** selected route (risk-coloured) and its checkpoints →
other routes and their muted checkpoints → route labels → heatmap → muted basemap.
**Bottom bar:** slider (0 = departure), time label, heatmap toggle.

### 4.4 Design direction

- **Tone:** calm, operational, trustworthy. A tool used for hours by professionals, not a
  marketing page. No decorative illustration, no gradients for their own sake.
- **Density:** information-dense like a dispatch console: compact cards, tabular numerals,
  aligned columns, units always shown. Whitespace for grouping, not padding.
- **Colour:** the basemap and chrome are low-saturation neutrals, so **risk is the only
  saturated colour on screen** and draws the eye to danger. One ordered risk scale shared by
  route lines, markers, heatmap, legend, bars and badges (rule.md §9). It increases in both
  hue and lightness contrast from Low to No Travel so the order survives greyscale; it avoids
  a red/green pair, and is checked for protanopia, deuteranopia and tritanopia. No Travel is
  the most extreme step and also carries a pattern/icon; UNKNOWN is neutral with a hatch and
  "?" so it can never be mistaken for Low.
- **Redundant encoding:** every risk display has colour + text or shape (rule.md §11).
- **Motion:** short and purposeful (selection highlight, camera fit, heatmap hour
  cross-fade ≤ 150 ms); none that delays information; all removed under reduced motion.
- **Typography:** one clean sans family with tabular figures; clear hierarchy of at most 4
  sizes in the panel.

---

## 5. Data and external APIs

Final provider choice is in ARCHITECTURE.md §0 and §8 (TomTom, Geoapify, Open-Meteo, OpenFreeMap). Requirements:

| Need | Requirement | Candidates (to evaluate) |
|---|---|---|
| Routing | ≥ 3 alternatives or via-point support; geometry; per-segment durations; road names; truck profile with a fixed gross weight (A-18); US coverage | HERE Routing v8 (truck mode, alternatives), TomTom Routing (truck params, `maxAlternatives`), Mapbox Directions (alternatives, no truck profile), OpenRouteService (HGV profile; check alternative-route distance limits), OSRM public demo (no SLA, dev only) |
| Geocoding / autocomplete | Type-ahead US places with coordinates; terms permit autocomplete | Mapbox, HERE Autosuggest, Geoapify, Photon. Nominatim's usage policy forbids autocomplete. |
| Hourly forecast | ≥ 48 h hourly (ideally ≥ 7 days) per point: sustained wind, gusts, liquid precipitation rate, snowfall rate; multi-point batching | Open-Meteo (no key, multi-location, non-commercial free tier), Tomorrow.io (small free quota), NWS api.weather.gov (US only; precipitation not hourly rate) |
| Timezone from coordinates | IANA zone for origin/destination | Offline lookup library on backend; no API needed |
| Basemap tiles | Muted vector style, free tier, domain-restricted public token | MapTiler, Stadia, Mapbox, Protomaps |

Constraints: free tiers only; all secret keys on the backend; each provider's quota, terms
(caching, attribution, commercial use) and attribution text recorded in the README (rule.md
§14); units converted in the client layer (rule.md §6).

---

## 6. Deliverables

1. **Public GitHub repository** following rule.md (layout §4, commits §1–3, tests §12).
2. **Hosted application:** public URL for the frontend and backend, keys configured, warm
   enough to meet NFR-R6, linked from the README.
3. **5–10 min walkthrough video** (Loom): problem and user (0:30), live demo of the main flow
   incl. slider and route comparison (3:00), risk and recommendation logic with the boundary
   decisions and tests (2:00), performance demo (trace or fps overlay, 1:00), code
   structure and tests (1:30), trade-offs and what's next (1:00).
4. **README.md** with the contents required by rule.md §14, including the boundary and
   UNKNOWN decisions, mile attribution, provider limits and the assumptions in §7 below.

---

## 7. Decisions, open questions and working assumptions

**Decided** rows were answered in the orchestrator review of 2026-12-05 (or are settled in
rule.md) and are no longer open. **Assumption** rows are what we build unless the question is
answered otherwise.

| ID | Question | Status | Answer / working assumption |
|---|---|---|---|
| A-01 | Is the brief's wind threshold sustained wind or gusts? | Decided | **Sustained 10 m wind.** Gusts are display-only in checkpoint details; the README notes the choice. |
| A-02 | Does "rain" include snow water equivalent? | Assumption | **Liquid only** (rain + showers). Snow is judged by snowfall rate. Counting both would double-count snow. |
| A-03 | Is the 10/25/50 mi interval fixed or chosen? | Assumption | **User-selectable, default 25** (FR-04). |
| A-04 | Is "load weight" cargo or gross vehicle weight? | Decided | **Cargo**, 0–80,000 lb. 80,000 is a sanity cap, not a legal cargo limit. The field says "cargo, not gross vehicle weight" because the brief's 30,000 / 40,000 lb load rules only make sense for cargo (FR-03). |
| A-05 | How far ahead may departure be? | Decided | **Now − 15 min to now + 48 h.** |
| A-06 | Is the slider relative to now or to departure? | Decided | **Departure:** 0 = departure, 48 = departure + 48 h (FR-20). The heatmap exists to show weather along the trip; anchoring to "now" would push most of a later trip off the slider. When departure is "now" this is identical to the brief's literal "0–48 h from now". The README records this reasoning. |
| A-07 | Forecast horizon for checkpoint risk beyond 48 h? | Assumption | Provider's hourly horizon, **≥ 7 days**; beyond it → UNKNOWN. This also guarantees departure + 48 h is always in range (A-05, A-06). |
| A-08 | Geographic scope? | Decided | **Contiguous US (lower 48).** Autocomplete restricted to it; Alaska, Hawaii, Canada and Mexico out of scope. |
| A-09 | Should ETAs include HOS breaks? | Decided | **No.** Continuous driving; stated in the UI and README. |
| A-10 | Should ETAs include live traffic? | Assumption | **No.** Provider's typical durations. |
| A-11 | Corridor width for the heatmap? | Assumption | **30 mi each side** of any route; tunable constant. |
| A-12 | Which timezone for displayed times? | Assumption | **Origin's timezone** everywhere, labelled. Destination-local arrival is Won't (this release). |
| A-13 | Is a recorded-weather scenario acceptable? | Decided | **Won't (this release)** (FR-25, §1.6): not in the brief. |
| A-14 | How are miles attributed to checkpoints? | Assumption | **Nearest checkpoint** (half-gap each side); documented in README. |
| A-15 | Numeric scale for "average risk"? | Assumption | **LOW 0 … NO_TRAVEL 4**, mile-weighted over known miles. |
| A-16 | How does UNKNOWN affect ranking? | Decided | **Excluded from all keys**; a route with undefined average risk (all UNKNOWN) sorts last; low-confidence flag at > 10% UNKNOWN on any route; recommendation withheld if all UNKNOWN; worse coverage on the winner is always stated in the explanation (FR-14). |
| A-17 | What if the provider gives < 3 routes? | Assumption | **Via-point candidates, then an honest notice** (FR-06): "only N exist" only when every routing call answered, otherwise "the N found in time; more may exist"; never duplicates. |
| A-18 | Truck vs car routing profile? | Decided | **Truck profile with a fixed 80,000 lb gross weight** (a fully loaded tractor-trailer), so the routes are valid for any accepted cargo and never change with load. Load weight affects risk only. Documented in the README (ARCHITECTURE §9 C-3). |
| A-19 | Is No Travel ranked before Severe? | Decided | Settled in rule.md §7 (yes). |
| A-20 | What truck dimensions are routes computed for? | Assumption | **A tractor with a 53 ft semitrailer: 72 ft long, 8 ft 6 in wide, 13 ft 6 in high** (21.95 × 2.59 × 4.11 m), fixed like the weight (A-18). Source: FHWA, *Federal Size Regulations for Commercial Motor Vehicles* (FHWA-HOP-04-022), https://ops.fhwa.dot.gov/freight/publications/size_regs_final_rpt/index.htm. Width is the federal 102 in limit on the National Network. There is no federal height limit; most states allow 13 ft 6 in to 14 ft, and we take the lowest, so routes avoid every bridge a legal truck might not clear. Most states allow a 53 ft semitrailer without a permit. There is no federal overall length limit for a tractor-semitrailer, so 72 ft is our estimate: the 53 ft trailer plus about 19 ft for a sleeper tractor and the coupling gap. Each value errs towards the larger truck, so a route that fits it fits a typical rig. |
