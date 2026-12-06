# STORY-01 — Scaffolding, tooling and CI

| | |
|---|---|
| Status | Done — merged to main in 24354bb |
| Branch | `story/STORY-01-setup-scaffolding` |
| Depends on | — |
| External prerequisites | None (no API keys needed) |
| PRD | NFR-R7 (health), §3.6 security (env handling), §6 deliverable 1 (repo) |
| ARCHITECTURE | §2.1, §3.1, §5.1, §5.4 (tokens stub), §5.6 (bundle script), §6, §7.1 (Dockerfile), §7.2, §7.3 |
| rule.md | §4, §5, §6, §9, §12, §14 |

## Goal

Create both projects, every lint/type/test tool, the root Dockerfile and CI, so every later
story starts from a green pipeline. User-visible outcome: `GET /api/v1/health` answers and the
built SPA shell loads from the same Django process.

## Scope

**In**
- `backend/`: uv project pinned to Python `>=3.12,<3.13`; Django 5.2 + DRF; `config/` project;
  empty packages `truckwx/domain`, `truckwx/clients`, `truckwx/services`, `truckwx/api`;
  `pyproject.toml` with ruff (format + lint + isort + `banned-api` for `httpx`/`requests`
  outside `truckwx/clients`), mypy (`--strict` on `truckwx/domain`), pytest + pytest-django,
  coverage (branch, `fail_under=100` scoped to `truckwx/domain`); `uv.lock`.
- Settings from env only: `DJANGO_SECRET_KEY` (startup fails when `DJANGO_DEBUG` is false and
  it is unset), `DJANGO_DEBUG` default false, `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`,
  `CORS_ALLOWED_ORIGINS`, `LOG_LEVEL`, `USE_TZ = True`, `LocMemCache` (`MAX_ENTRIES=30000`),
  WhiteNoise serving `frontend/dist` with SPA fallback to `index.html`, `GZipMiddleware`.
- `GET /api/v1/health` per ARCHITECTURE §3.1 (`upstreams` reports `configured`/`missing` from
  env presence; `weather` = `configured_free` or `configured_paid`).
- `frontend/`: Vite + React 19 + TS (`strict`, `noUncheckedIndexedAccess`), ESLint
  (`no-explicit-any: error`), Prettier, Vitest + Testing Library + MSW, Playwright config,
  `src/design/tokens.ts` stub + `virtual:tokens.css` Vite plugin, `.nvmrc` (22), `engines`.
- npm scripts used by every later story: `typecheck`, `lint`, `format:check`, `test`, `build`,
  `check:bundle` (`scripts/check-bundle.mjs`, ARCHITECTURE §5.6), `e2e`, `perf:slider`
  (placeholder that exits 0 with "not yet implemented" until STORY-11), `lhci` (placeholder
  until STORY-12).
- `backend/.env.example`, `frontend/.env.example` exactly as ARCHITECTURE §7.2.
- Root multi-stage `Dockerfile` (ARCHITECTURE §7.1) and gunicorn command.
- `.github/workflows/ci.yml` with jobs `backend`, `frontend`, `e2e` (one Playwright smoke test:
  page loads, no console errors), `rules` (rule.md §2, §5, §9, §15 greps).
- `README.md` skeleton: overview, quick start (backend, frontend), env table (every variable in
  both `.env.example` files), how to run tests, "Decisions" section listing the rule.md §4
  layout entries.

**Out**
- Any domain logic, clients, real UI, deploy (STORY-02), Lighthouse assertions (STORY-12).

## Acceptance criteria

1. `cd backend && uv sync --frozen && uv run ruff format --check . && uv run ruff check . &&
   uv run mypy truckwx/domain && uv run pytest --cov` all exit 0.
2. `cd frontend && npm ci && npm run typecheck && npm run lint && npm run format:check &&
   npm test && npm run build && npm run check:bundle` all exit 0.
3. `uv run pytest tests/api/test_health.py` asserts `GET /api/v1/health` → 200 with keys
   `status`, `version`, `upstreams.routing|geocoding|weather`; with `TOMTOM_API_KEY` unset,
   `upstreams.routing == "missing"`.
4. Starting Django with `DJANGO_DEBUG=false` and no `DJANGO_SECRET_KEY` exits non-zero with a
   clear message (test or documented command `uv run python manage.py check --deploy`).
5. A file in `truckwx/domain` that imports `httpx` fails `ruff check` (verify with a temporary
   file; not committed).
6. `scripts/check-bundle.mjs` fails when the initial chunk exceeds 250 KB gzip (unit-tested
   with a fake manifest) and prints each chunk's size.
7. `docker build .` succeeds (QA may run this in CI or on Railway if Docker is not running
   locally) and the image serves `/api/v1/health` and `/` on `$PORT`.
8. CI on the story branch is green for all four jobs. The `rules` job fails on a commit whose
   message contains a forbidden word (verified with a throwaway branch, then deleted).
9. Every env var read in code appears in the matching `.env.example` and the README env table.
10. `git config core.hooksPath` is documented in the README quick start.

## Design acceptance

n/a: no UI (the SPA shell is an unstyled placeholder replaced in STORY-12).

## Performance checks

- AC 6 bundle check wired into CI.

## Tests the engineer must add

- `tests/api/test_health.py` (configured / missing upstreams).
- `tests/test_settings.py` (secret-key guard, DEBUG default false).
- Frontend: one Vitest test of the tokens plugin output; one Playwright smoke test.
- `scripts/check-bundle.test.mjs` (over/under budget).

## Dependencies

None. First story.

## Definition of done

rule.md §13: AC met and demonstrated; tests added and every rule.md §12 check passes; QA
≥ 97/100; design director: n/a (no UI); rules check (rule.md §15) clean; README updated;
`story/STORY-01-setup-scaffolding` rebased on `main`, merged with `git merge --ff-only`, `main`
pushed. Commits use `Refs: STORY-01`.
