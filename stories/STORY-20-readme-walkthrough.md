# STORY-20 — README completion and walkthrough prep

| | |
|---|---|
| Branch | `story/STORY-20-readme-walkthrough` |
| Depends on | STORY-18 (last story) |
| External prerequisites | Deployed app with `TOMTOM_API_KEY`, `GEOAPIFY_API_KEY` and Hobby plan (for AC 3–4). |
| PRD | §6 deliverables 1–4, NFR-R6 |
| ARCHITECTURE | §7.4, §10 R6 |
| rule.md | §14 (README contents), §2 (no attribution anywhere) |

## Goal

Make the submission self-explanatory: a complete README and a walkthrough script for the
5–10 min video.

## Scope

**In**
- README per rule.md §14: overview, live URL, quick start, env table, architecture summary
  (diagram), external APIs and limits, risk/recommendation rules and boundary decisions
  (rule.md §7), UNKNOWN handling, mile attribution, slider anchoring, decisions and trade-offs
  (all PRD §7 decided items and ARCHITECTURE ADRs in short form), tests, deployment,
  performance results, known limitations, and a short "Not built" list taken from PRD §1.6.
- Walkthrough outline in a README "Walkthrough" section (no new top-level directory): timed
  script per PRD §6 item 3 and the checklist of what to show.

**Out**
- Recording the video itself (done by the user from the outline); new features.
- Won't (PRD §1.6): the warm-up script. The README says the first request after idle can be
  slow.

## Acceptance criteria

1. README contains every rule.md §14 section (checklist in the PR); every env var in both
   `.env.example` files appears in the env table; every PRD §7 "Decided" item is stated.
2. A fresh clone following only the README quick start runs backend and frontend locally and
   all tests pass (QA performs this on a clean directory).
3. **Live:** the live URL in the README loads S1 and completes a reference search.
4. **Live:** the README's performance numbers match the STORY-18 measurements.
5. Walkthrough outline covers PRD §6 item 3 sections with timings summing to 7–9 minutes and
   lists the exact trips, load values and slider moments to show. Live weather may be calm on
   the recording day, so the outline names a trip and departure with active weather to pick
   the day before, and shows the risk rules through the boundary tests and the explanation.
6. rule.md §2 check over the whole history returns nothing; no README text mentions AI
   attribution.
7. Links in README resolve (link-check script or manual list in the PR).

## Design acceptance

n/a: no UI change (README screenshots, if added, are taken from the final build at 1440 px).

## Performance checks

- AC 4 (numbers match STORY-18).

## Tests the engineer must add

- None beyond the link check; this story changes documentation only.

## Dependencies

STORY-18. External: live keys and Hobby plan for AC 3–4.

## Definition of done

rule.md §13: AC met; tests and rule.md §12 checks pass; QA ≥ 97/100; design director: n/a (no
UI); rules check clean; `story/STORY-20-readme-walkthrough` merged with `--ff-only`, `main`
pushed. Commits use `Refs: STORY-20`.
