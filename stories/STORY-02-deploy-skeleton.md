# STORY-02 — Deploy skeleton on Vercel

| | |
|---|---|
| Status | Done — merged to main in cd28b53 |
| Branch | `story/STORY-02-deploy-skeleton` |
| Depends on | STORY-01 |
| External prerequisites | **Vercel Hobby account (free, no card)** and a `VERCEL_TOKEN` (user; provided). API keys are *not* needed for this story. |
| PRD | NFR-R6, NFR-R7, §3.6, §6 deliverable 2 (hosted app) |
| ARCHITECTURE | §7.1, §7.2, §7.3 (deploy), §7.4, ADR-10, risk R6 |
| rule.md | §3 (`main` always deployable), §5, §14 (deployment section) |

Hosting changed twice before this story was built: Railway's trial expired (a paid plan is
required) and Hugging Face Docker Spaces now need PRO (402 on create). Both are recorded as
rejected alternatives in ARCHITECTURE §7.1.

## Goal

Get the STORY-01 app running on Vercel Hobby with auto-deploy from a green `main`, so hosting
risk is retired before feature work. User-visible outcome: a public URL serving the SPA shell
and `/api/v1/health`.

## Scope

**In**
- One Vercel project, same origin (ADR-10): the built SPA as static output, Django as one
  Python function (`api/index.py`) behind `/api/`; `vercel.json` rewrites (`/api/*` to the
  function, every other non-file path to `index.html`) and immutable caching of hashed assets.
- Production env vars in Vercel (`DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`,
  `CSRF_TRUSTED_ORIGINS`, plus the API keys); `DJANGO_DEBUG` stays unset (false).
- A GitHub Actions `deploy` job on push to `main` that `needs` every check job; Vercel's Git
  integration stays off. Manual `vercel deploy --prod` documented as fallback.
- `/api/v1/health` reports `routing`/`geocoding` as `configured` or `missing` from the keys.
- Post-deploy smoke: a script `frontend/scripts/smoke-deploy.mjs <url>` checking `/`,
  `/api/v1/health`, an unknown SPA path (returns `index.html`), the API error shape and
  response headers (`Cache-Control: immutable` on hashed assets).
- README "Deployment" section and live URL.

**Out**
- Custom domain. The Docker image stays as the portable/local option; it is not deployed.

## Acceptance criteria

1. `node frontend/scripts/smoke-deploy.mjs https://truckwx.vercel.app` exits 0.
2. `GET /api/v1/health` on the live URL → 200 JSON matching ARCHITECTURE §3.1.
3. `GET /some/deep/link` → 200 `text/html` (SPA fallback); a hashed asset has
   `Cache-Control` containing `immutable` and is served brotli/gzip when requested.
4. `DEBUG` is off in production: `GET /does-not-exist-api` under `/api/v1/` returns the rule.md
   §6 JSON error shape, not a Django debug page.
5. A push to `main` with green CI deploys automatically; a commit with red CI does not deploy
   (verified once with the CI run links in the PR notes).
6. **Free Vercel Hobby, public URL live:** the production URL answers without Deployment
   Protection, and after ≥ 20 min with no traffic the first `GET /api/v1/health` answers in
   < 10 s (NFR-R6). Record the measured time in the README.
7. No secret appears in the repo or in build logs (rule.md §5 grep; Vercel env vars and
   GitHub secrets only).
8. README contains the live URL, the deploy steps, the manual `vercel deploy --prod` fallback
   and the Vercel Hobby requirement.

## Verification

- AC 5, red CI: on the throwaway branch `chore/deploy-probe` (deleted after) the rules job
  was failed on purpose, and the deploy job was skipped:
  [run 47582447701](https://github.com/786raees/weather-aware-truck-routing/actions/runs/47582447701).
- AC 5, green CI: on the same branch, with all four check jobs green, the deploy job ran,
  built and reached `vercel deploy`, which Vercel blocked with `TEAM_ACCESS_REQUIRED`
  because GitHub `786raees` was not yet a Login Connection on the Vercel account:
  [run 47582152854](https://github.com/786raees/weather-aware-truck-routing/actions/runs/47582152854).
  The account is now linked.
- AC 5, green CI on `main`: the first push to `main` (cd28b53) passed the four check jobs,
  and the deploy job built, deployed to production and smoke-checked
  https://truckwx.vercel.app (6/6 PASS):
  [run 47596169287](https://github.com/786raees/weather-aware-truck-routing/actions/runs/47596169287),
  deploy job [145913792891](https://github.com/786raees/weather-aware-truck-routing/actions/runs/47596169287/job/145913792891).

## Design acceptance

n/a: no UI.

## Performance checks

- AC 6 (cold first response < 10 s).
- Function bundle size logged by the deploy job, under Vercel's 500 MB Python limit.

## Tests the engineer must add

- `smoke-deploy.mjs` with a unit test against a local server (or a mocked fetch) for each
  check.
- A backend test that the Vercel entry point exposes Django's WSGI app.

## Dependencies

STORY-01. External: Vercel Hobby account and token (provided).

## Definition of done

rule.md §13: AC met and demonstrated; tests added and every rule.md §12 check passes; QA
≥ 97/100; design director: n/a (no UI); rules check clean; README updated (deployment, URL);
`story/STORY-02-deploy-skeleton` rebased on `main`, merged with `--ff-only`, `main` pushed.
Commits use `Refs: STORY-02`.
