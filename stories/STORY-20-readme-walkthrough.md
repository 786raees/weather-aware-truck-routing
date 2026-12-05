# STORY-20 — README completion, warm-up script and walkthrough prep

| | |
|---|---|
| Branch | `story/STORY-20-readme-walkthrough` |
| Depends on | STORY-19 (last story) |
| External prerequisites | Deployed app with `TOMTOM_API_KEY`, `GEOAPIFY_API_KEY` and Hobby plan (for AC 3–5). |
| PRD | §6 deliverables 1–4, NFR-R6, risk R1 mitigation |
| ARCHITECTURE | §7.4, §10 R1/R6 |
| rule.md | §14 (README contents), §2 (no attribution anywhere) |

## Goal

Make the submission self-explanatory: a complete README, a warm-up script that primes the
cache for the reference trips before review, and a walkthrough script for the 5–10 min video.

## Scope

**In**
- README per rule.md §14: overview, live URL, quick start, env table, architecture summary
  (diagram), external APIs and limits, risk/recommendation rules and boundary decisions
  (rule.md §7), UNKNOWN handling, mile attribution, slider anchoring, decisions and trade-offs
  (all PRD §7 decided items and ARCHITECTURE ADRs in short form), tests, deployment,
  performance results, known limitations.
- `frontend/scripts/warm-up.mjs <url>`: runs the five reference trips plus the storm scenario
  against the live app, respecting throttles, printing timings.
- Walkthrough outline in a README "Walkthrough" section (no new top-level directory): timed
  script per PRD §6 item 3 and the checklist of what to show.

**Out**
- Recording the video itself (done by the user from the outline); new features.

## Acceptance criteria

1. README contains every rule.md §14 section (checklist in the PR); every env var in both
   `.env.example` files appears in the env table; every PRD §7 "Decided" item is stated.
2. A fresh clone following only the README quick start runs backend and frontend locally and
   all tests pass (QA performs this on a clean directory).
3. **Live:** `node frontend/scripts/warm-up.mjs <url>` completes with exit 0 and prints per-trip
   timings; a second run is warm (assessments + heatmap ≤ 1.5 s p95).
4. **Live:** the live URL in the README loads S1 and completes a reference search.
5. Walkthrough outline covers PRD §6 item 3 sections with timings summing to 8–9 minutes and
   lists the exact trips, load values and slider moments to show.
6. rule.md §2 check over the whole history returns nothing; no README text mentions AI
   attribution.
7. Links in README resolve (link-check script or manual list in the PR).

## Design acceptance

n/a: no UI change (README screenshots, if added, are taken from the final build at 1440 px).

## Performance checks

- AC 3 warm timings.

## Tests the engineer must add

- Unit test for `warm-up.mjs` argument handling and throttle pacing (mocked fetch).

## Dependencies

STORY-19. External: live keys and Hobby plan for AC 3–4.

## Definition of done

rule.md §13: AC met; tests and rule.md §12 checks pass; QA ≥ 97/100; design director: n/a (no
UI); rules check clean; `story/STORY-20-readme-walkthrough` merged with `--ff-only`, `main`
pushed. Commits use `Refs: STORY-20`.
