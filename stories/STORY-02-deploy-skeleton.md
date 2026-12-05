# STORY-02 — Deploy skeleton on Railway

| | |
|---|---|
| Branch | `story/STORY-02-deploy-skeleton` |
| Depends on | STORY-01 |
| External prerequisites | **Railway workspace confirmed on the Hobby plan** (user). API keys are *not* needed for this story. |
| PRD | NFR-R6, NFR-R7, §3.6, §6 deliverable 2 (hosted app) |
| ARCHITECTURE | §7.1, §7.2, §7.3 (deploy), §7.4, risk R6 |
| rule.md | §3 (`main` always deployable), §5, §14 (deployment section) |

## Goal

Get the STORY-01 image running on Railway with auto-deploy from a green `main`, so hosting risk
is retired before feature work. User-visible outcome: a public URL serving the SPA shell and
`/api/v1/health`.

## Scope

**In**
- Railway project + service from the root `Dockerfile`; `$PORT` binding; production env vars
  (`DJANGO_SECRET_KEY`, `DJANGO_DEBUG=false`, `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`).
- GitHub integration on `main` with "Wait for CI"; manual `railway up` documented as fallback.
- `/api/v1/health` reports `routing`/`geocoding` as `missing` until the user adds keys.
- Post-deploy smoke: a script `frontend/scripts/smoke-deploy.mjs <url>` checking `/`,
  `/api/v1/health`, an unknown SPA path (returns `index.html`), and response headers
  (`Cache-Control: immutable` on hashed assets).
- README "Deployment" section and live URL.

**Out**
- API keys (added when the user provides them; no code change needed), custom domain.

## Acceptance criteria

1. `node frontend/scripts/smoke-deploy.mjs https://<app>.up.railway.app` exits 0.
2. `GET /api/v1/health` on the live URL → 200 JSON matching ARCHITECTURE §3.1.
3. `GET /some/deep/link` → 200 `text/html` (SPA fallback); a hashed asset has
   `Cache-Control` containing `immutable` and is served brotli/gzip when requested.
4. `DEBUG` is off in production: `GET /does-not-exist-api` under `/api/v1/` returns the rule.md
   §6 JSON error shape, not a Django debug page.
5. A push to `main` with green CI deploys automatically; a commit with red CI does not deploy
   (verified once via Railway deploy history, screenshot or log link in the PR notes).
6. **Always-on (needs Hobby confirmation):** after ≥ 20 min with no traffic, the first
   `GET /api/v1/health` answers in < 10 s (NFR-R6). Record the measured time in the README.
7. No secret appears in the repo or in build logs (rule.md §5 grep; Railway variables only).
8. README contains the live URL, the deploy steps, the fallback `railway up` and the Hobby-plan
   requirement.

AC 6 is checked once the user confirms the Hobby plan; AC 1–5, 7, 8 can be verified on any
Railway plan.

## Design acceptance

n/a: no UI.

## Performance checks

- AC 6 (cold first response < 10 s).

## Tests the engineer must add

- `smoke-deploy.mjs` with a unit test against a local `vite preview` + Django run (or a mocked
  fetch) for each check.

## Dependencies

STORY-01. External: Railway Hobby confirmation (AC 6).

## Definition of done

rule.md §13: AC met and demonstrated; tests added and every rule.md §12 check passes; QA
≥ 97/100; design director: n/a (no UI); rules check clean; README updated (deployment, URL);
`story/STORY-02-deploy-skeleton` rebased on `main`, merged with `--ff-only`, `main` pushed.
Commits use `Refs: STORY-02`.
