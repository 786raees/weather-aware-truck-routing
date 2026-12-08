# Stories — Weather-Aware Truck Routing

Order follows ARCHITECTURE.md §11. Three of its 16 steps were split because each was too big
for one focused engineering pass:

- §11 step 7 → STORY-07 (API foundation + places), STORY-08 (routing), STORY-09 (assessments).
- §11 step 8 → STORY-10 (heatmap backend), STORY-11 (WebGL layer).
- §11 step 10 → STORY-13 (trip form), STORY-14 (search flow: hooks, progress, cancellation).
- The scenario client listed under §11 step 6 was STORY-19; it is **Removed** (see the Scope paragraph below).

**Scope (2026-12-07).** The product is now what the brief requires and nothing more; PRD §1.6
lists each cut and its reason. Only unbuilt work was cut: everything already on `main` or on
the STORY-11/12/13 branches stays, even where the product UI around it is cut (for example the
heatmap layer's variable switch and hover lookup, and the `/heatmap` per-variable channels).
STORY-14–18 and 20 were rewritten to match; STORY-19 is Removed; STORY-11–13 carry a scope
note listing review demands that no longer gate them. No story was renumbered.

Every story follows rule.md §3 (branch `story/STORY-NN-slug`, `--ff-only` merge) and §13
(QA ≥ 97, design ≥ 97 or n/a, rules check clean). Commits use `Refs: STORY-NN`.

**Keys and hosting.** `TOMTOM_API_KEY` and `GEOAPIFY_API_KEY` are provided, and hosting is
Vercel Hobby (free; Railway's trial expired and Hugging Face Docker Spaces need PRO). No
story depends on live calls for its tests: all work runs on recorded or hand-built fixtures
and mocks, and each live check is a separate acceptance item marked **Live**. Where a story
says "Hobby", it now means the Vercel Hobby deployment.

## Index

| ID | Title | Depends on | PRD covered | Live prerequisite | Status |
|---|---|---|---|---|---|
| [STORY-01](STORY-01-setup-scaffolding.md) | Scaffolding, tooling and CI | — | NFR-R7, §3.6, §6.1 | — | Done |
| [STORY-02](STORY-02-deploy-skeleton.md) | Deploy skeleton on Vercel | 01 | NFR-R6, NFR-R7, §3.6, §6.2 | Vercel Hobby (AC 6) | Done |
| [STORY-03](STORY-03-domain-risk.md) | Domain: risk classification | 01 | FR-10, FR-11, FR-04 | — | Done |
| [STORY-04](STORY-04-domain-route-math.md) | Domain: sampling, attribution, ETA, forecast hour | 03 | FR-07, FR-08, FR-09, FR-11, FR-19/20 slot rule | — | Done |
| [STORY-05](STORY-05-domain-decision.md) | Domain: summary, recommendation, explanation | 03, 04 | FR-12, FR-13, FR-14, FR-15 | — | Done |
| [STORY-06](STORY-06-weather-client.md) | Weather client and service (Open-Meteo) | 04 | FR-09, FR-11, FR-24, NFR-P6, NFR-R1/R2/R3/R5 | — | Done |
| [STORY-07](STORY-07-api-foundation-places.md) | API foundation and place search | 06 | FR-01, FR-02, FR-24, NFR-P6, NFR-P9, NFR-R1/R2/R4, §3.6 | Geoapify key (AC 11) | Done |
| [STORY-08](STORY-08-routing-api.md) | Routing: TomTom, three distinct routes, `/routes` | 04, 07 | FR-06, FR-07, FR-24, NFR-P3, NFR-R1/R2/R5 | TomTom key (AC 12) | Done |
| [STORY-09](STORY-09-assessments-api.md) | Assessment service and `/assessments` | 05, 06, 08 | FR-02–FR-04, FR-07–FR-15, FR-24, NFR-P4, NFR-P5, NFR-R3 | TomTom key (AC 13) | Done |
| [STORY-10](STORY-10-heatmap-api.md) | Heatmap backend `/heatmap` | 09 | FR-19, FR-20, FR-24, NFR-P4, NFR-P8, NFR-R5 | — | Done |
| [STORY-11](STORY-11-heatmap-webgl-layer.md) | Heatmap WebGL2 layer | 10 | FR-19, NFR-P1, NFR-P2, NFR-P8, §3.5 | — | Done |
| [STORY-12](STORY-12-frontend-shell.md) | Frontend shell, tokens, empty state | 11 | §3.3, §3.4, §3.5, §4.2 S1/S11, §4.4, FR-24, NFR-P7 | — | Done |
| [STORY-13](STORY-13-trip-form.md) | Trip form | 07, 12 | FR-01–FR-04, §4.2 S2, NFR-P9 | Geoapify key (AC 14) | Done (merged before final review, user decision 2026-12-08) |
| [STORY-14](STORY-14-search-flow.md) | Search flow: hooks, progress, cancellation | 10, 13 | FR-04, FR-05, FR-23, FR-24, NFR-P3, NFR-P4, §4.2 S3 | Both keys (AC 9) | Not started |
| [STORY-15](STORY-15-map-results.md) | Map results: routes, checkpoints, labels | 14 | FR-08, FR-10, FR-16, FR-17, FR-18, NFR-P1, NFR-P2, §4.2 S4 | — | Not started |
| [STORY-16](STORY-16-results-panel.md) | Results panel: verdict, cards, explanation, one banner | 15 | FR-12–FR-15, FR-18, FR-23, FR-24, §4.2 S3–S8 | — | Not started |
| [STORY-17](STORY-17-timeline-heatmap.md) | Timeline slider, heatmap, toggle, legend | 11, 15 | FR-19, FR-20, FR-21, NFR-P1, NFR-P2 | — | Not started |
| [STORY-18](STORY-18-hardening.md) | Hardening: perf, main flow, responsive basics (Chromium) | 16, 17 | NFR-P1–P4, NFR-P7–P9, NFR-R6, §3.4 | Keys + Hobby (AC 8) | Not started |
| [STORY-19](STORY-19-recorded-scenario.md) | Recorded storm scenario | — | FR-25, S10: Won't | — | **Removed** |
| [STORY-20](STORY-20-readme-walkthrough.md) | README and walkthrough prep | 18 | §6.1–§6.4, NFR-R6 | Keys + Hobby (AC 3–4) | Not started |

Parallel lanes once STORY-01 is merged: backend domain (03 → 04 → 05) and STORY-02 can run
alongside each other; frontend work starts at STORY-11 once the heatmap fixtures exist.

## Coverage matrix

Every PRD requirement maps to at least one story. "Primary" is the story whose acceptance
criteria prove the requirement; "also" lists stories that build parts of it.

### Functional requirements

| PRD | Priority | Primary | Also |
|---|---|---|---|
| FR-01 Origin/destination autocomplete | Must | 13 | 07 |
| FR-02 Departure and timezone | Must | 13 | 07 (place tz), 09 (server validation) |
| FR-03 Load weight (cargo) | Must | 13 | 03 (bounds constant), 09 (server validation) |
| FR-04 Checkpoint interval (applies on the next search) | Must | 13, 14 | 03, 04, 09 |
| FR-05 Submission, cancel (stale: Won't) | Must | 14 | — |
| FR-06 Three distinct routes | Must | 08 | — |
| FR-07 ETA along a route | Must | 04 | 08 (time profile), 09 |
| FR-08 Checkpoint sampling, attribution | Must | 04 | 09, 15 (stretch colouring) |
| FR-09 Forecast at ETA | Must | 04 | 06, 09 |
| FR-10 Risk classification | Must | 03 | 09, 15 (driver text) |
| FR-11 UNKNOWN checkpoints | Must | 03, 09 | 04, 06, 16 (notice) |
| FR-12 Route risk summary | Must | 05 | 09 (re-score API built; no UI), 16 |
| FR-13 Recommendation (incl. avg `None` sorts last) | Must | 05 | 09, 16 |
| FR-14 Explanation (incl. coverage sentence) | Must | 05 | 09, 16 |
| FR-15 No Travel warning (badge, one warning; stretch list: Won't) | Must | 05, 16 | 09 |
| FR-16 Routes on the map | Must | 15 | — |
| FR-17 Checkpoints on the map | Must | 15 | — |
| FR-18 Route summaries (panel + map) | Must | 15, 16 | — |
| FR-19 Corridor heatmap (Overall in the UI; variable selector and tooltip: Won't) | Must | 17 | 10, 11 |
| FR-20 0–48 h slider (departure-anchored; play, truck, arrival tick: Won't) | Must | 17 | 04 (slot rule), 10 (49 hours) |
| FR-21 Legend | Must | 17 | — |
| FR-22 Checkpoint table / text alternative | Won't | — | — |
| FR-23 Progressive loading (slow notice: Won't) | Must | 14 | 16 (skeletons) |
| FR-24 Errors (one banner; offline: Won't) | Must | 16, 18 | 06, 07, 08, 12 (WebGL), 14 |
| FR-25 Recorded scenario | Won't | — | — |
| Should items inside Musts: swap (FR-01, built), lines before weather (FR-23); play (FR-20) and risk strip (FR-22) are Won't | Should | 13, 14/15 | — |

### Non-functional requirements

| PRD | Primary | Also |
|---|---|---|
| NFR-P1 60 fps, no long task > 50 ms | 17, 18 | 11, 15 |
| NFR-P2 Slider/selection within 1 frame, no network | 17 | 11, 15 |
| NFR-P3 Route lines p50 ≤ 3 s | 14 (live), 18 | 08 |
| NFR-P4 Full result p50 ≤ 6 s; warm weather p95 ≤ 1.5 s | 18 | 09, 10, 14 |
| NFR-P5 Re-score times | Won't | 09 (API built) |
| NFR-P6 25 s deadline → 504 | 06 | 07, 09 |
| NFR-P7 Bundle ≤ 250 KB, Lighthouse ≥ 90 | 12, 18 | 01 (script) |
| NFR-P8 Heatmap payload, off render path | 10, 11 | — |
| NFR-P9 Autocomplete ≤ 500 ms | 07, 13 (live) | — |
| NFR-R1 Timeouts, one retry, typed errors | 06 | 07, 08 |
| NFR-R2 Caching (no routing cache) | 06 | 07, 08 |
| NFR-R3 Partial weather → UNKNOWN | 06, 09 | — |
| NFR-R4 Per-IP throttle | 07 | — |
| NFR-R5 Free-tier budget (≥ 25 cold searches/day) | 06, 10 | 08 (≤ 5 routing calls) |
| NFR-R6 First response after idle < 10 s | 02 | 18, 20 |
| NFR-R7 Health endpoint | 01 | 02 |
| §3.3 Accessibility (Lighthouse ≥ 95, keyboard; 200% zoom and axe sweeps: Won't) | 12, 18 | 13, 15, 16, 17 |
| §3.4 Responsiveness (basics) | 12, 18 | 13–17 |
| §3.5 Chromium, WebGL fallback (other browsers: Won't) | 12, 18 | 11 |
| §3.6 Security and privacy | 01, 07 | 02 |

### UX states and deliverables

| PRD | Stories |
|---|---|
| S1 Empty | 12 |
| S2 Form invalid | 13 |
| S3 Loading | 14, 16 |
| S4 Results | 15, 16, 17 |
| S5 No Travel | 16 (one warning line) |
| S6 Partial data | 16 (one notice) |
| S7 Fewer than 3 routes | 16 (08 backend) |
| S8 Error | 16 (one banner), 18 |
| S9 Stale | Won't |
| S10 Recorded scenario | Won't |
| S11 No WebGL | 12 |
| §6.1 Repository | 01 (all stories) |
| §6.2 Hosted application | 02 |
| §6.3 Walkthrough video | 20 (outline; recording by the user) |
| §6.4 README | 01 (skeleton), every story, 20 (completion) |
