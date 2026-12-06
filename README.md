# Weather-Aware Truck Routing

Plan a US truck trip, compare up to three routes and see the forecast weather risk at the
truck's ETA along each one. A Django REST API does the routing, weather and risk work; a
React SPA shows the routes, checkpoints and a 0–48 h corridor heatmap. Both ship as one
site on one origin.

Live: **https://truckwx.vercel.app** (health: `/api/v1/health`).

Status: the deploy skeleton is live (STORY-02): the SPA shell and `/api/v1/health` run on
Vercel, and the risk domain is built (STORY-03, STORY-04). Search, map and heatmap are not
built yet. The architecture summary, external APIs and the rest of the rules are added by
the stories that build them. Design details: [ARCHITECTURE.md](ARCHITECTURE.md);
requirements: [PRD.md](PRD.md); project rules: [rule.md](rule.md).

## Quick start

Prerequisites: [uv](https://docs.astral.sh/uv/) (installs Python 3.12 for you) and Node 22
(`frontend/.nvmrc`).

Once per clone, enable the tracked commit hooks (rule.md §1–2):

```bash
git config core.hooksPath .githooks
```

### Backend

```bash
cd backend
cp .env.example .env          # then set DJANGO_DEBUG=true for local development
uv sync
uv run --env-file .env python manage.py runserver
```

`GET http://localhost:8000/api/v1/health` reports the service status and which upstream keys
are configured. With `DJANGO_DEBUG=false` the app refuses to start unless
`DJANGO_SECRET_KEY` is set to a real value (the `change-me` placeholder is rejected);
`uv run python manage.py check --deploy` shows the error.

To have Django serve the built SPA (as in production), run `npm run build` in `frontend/`
**before** starting `runserver`: the `frontend/dist` folder is picked up at startup, so
restart Django after the first build. For day-to-day UI work use `npm run dev` instead.

### Frontend

```bash
cd frontend
npm ci
npm run dev                   # http://localhost:5173, proxies /api to localhost:8000
```

### One container (as deployed)

```bash
docker build -t truckwx .
docker run --rm -p 8000:8000 -e DJANGO_SECRET_KEY=local-only truckwx
```

Django serves the API at `/api/v1/` and the built SPA at every other path on `$PORT`
(default 8000).

## Environment variables

Every variable is read from the environment only (rule.md §5). Copy the `.env.example` in each
project. `VITE_*` values are compiled into the public bundle, so they never hold secrets.

| Name | Project | Required | Example | Purpose |
|---|---|---|---|---|
| `DJANGO_SECRET_KEY` | backend | Yes, unless `DJANGO_DEBUG=true` | `change-me` | Django signing key; startup fails in production if it is unset or still `change-me` |
| `DJANGO_DEBUG` | backend | No (default `false`) | `false` | Debug mode; never `true` in production |
| `DJANGO_ALLOWED_HOSTS` | backend | No (default `localhost,127.0.0.1`) | `truckwx.vercel.app` | Comma-separated host names Django answers |
| `CSRF_TRUSTED_ORIGINS` | backend | No | `https://truckwx.vercel.app` | Comma-separated trusted origins for unsafe methods |
| `CORS_ALLOWED_ORIGINS` | backend | No | *(empty)* | Comma-separated origins; empty when the SPA is same-origin |
| `TOMTOM_API_KEY` | backend | For routing | `your-tomtom-key` | TomTom Routing API key (secret) |
| `GEOAPIFY_API_KEY` | backend | For place search | `your-geoapify-key` | Geoapify Autocomplete key (secret) |
| `OPEN_METEO_API_KEY` | backend | No | *(empty)* | Paid Open-Meteo key; empty uses the free endpoint |
| `TOMTOM_BASE_URL` | backend | No | `https://api.tomtom.com` | TomTom API base URL |
| `GEOAPIFY_BASE_URL` | backend | No | `https://api.geoapify.com` | Geoapify API base URL |
| `OPEN_METEO_BASE_URL` | backend | No | `https://api.open-meteo.com` | Open-Meteo API base URL |
| `LOG_LEVEL` | backend | No (default `INFO`) | `INFO` | Root log level |
| `PORT` | container | No (default `8000`) | `8000` | Port gunicorn binds to in the Docker image; Vercel and `runserver` ignore it |
| `VITE_API_BASE_URL` | frontend | No | `/api/v1` | API base URL; same-origin by default |
| `VITE_MAP_STYLE_URL` | frontend | No | `https://tiles.openfreemap.org/styles/positron` | Basemap style URL (public, no key) |

`PORT` is not in `backend/.env.example`: only the Dockerfile's gunicorn command reads it.

## Deployment

The app runs on **Vercel Hobby** (free, no card) as one project at
https://truckwx.vercel.app. `vercel.json` builds the SPA into static output and runs Django
as one Python function (`api/index.py`) for `/api` and every `/api/` path. Any other path
that is not a built file falls back to `index.html`, except a missing `/assets/*` file,
which is a plain 404. Same origin, so no CORS. Details: ARCHITECTURE §7.1.

- **Auto-deploy:** the CI `deploy` job runs only after the backend, frontend, e2e and rules
  jobs pass, so a red `main` never deploys. On every push it runs `vercel pull` and
  `vercel build --prod` and fails unless the build used Python 3.12 and the function
  payload is under Vercel's 500 MB Python limit (47.3 MB now). On `main` it then runs
  `vercel deploy --prebuilt --prod` and
  `node frontend/scripts/smoke-deploy.mjs https://truckwx.vercel.app`. Vercel's Git
  integration is off. Repo secrets: `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID`.
- **Requirements:** a Vercel Hobby account with the GitHub account that authors the commits
  linked under Account Settings → Authentication → Login Connections. Without that link,
  Hobby blocks CI deploys with `TEAM_ACCESS_REQUIRED`.
- **Env vars:** set once per environment, piping the value so it is never echoed:
  `printf '%s' "$VALUE" | vercel env add TOMTOM_API_KEY production --sensitive`. Production
  needs `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS=truckwx.vercel.app`,
  `CSRF_TRUSTED_ORIGINS=https://truckwx.vercel.app`, `TOMTOM_API_KEY` and
  `GEOAPIFY_API_KEY`. Preview uses its own secret key, `.vercel.app` and
  `https://*.vercel.app`.
- **Manual fallback:** from a clean checkout, `vercel link --project
  weather-aware-truck-routing`, then `vercel deploy --prod` (Vercel builds remotely). Pass
  `--token` instead of running `vercel login`.
- **Python dependencies:** the function installs `api/requirements.txt`, exported from the
  lock. After changing backend dependencies, run
  `uv export --frozen --no-dev --no-emit-project -o ../api/requirements.txt` in `backend/`;
  CI fails if the file drifts. Python 3.12 is pinned for Vercel in `api/.python-version`.
- **Smoke check:** `node frontend/scripts/smoke-deploy.mjs <url>` checks the SPA shell, the
  SPA fallback, `/api/v1/health`, the JSON 404 for unknown API paths, the plain 404 for a
  missing asset and the immutable, compressed hashed assets.
- **Cold start (NFR-R6):** an idle function starts a fresh instance on the next request.
  Measured 2026-12-06 from Pakistan after 21 min 40 s with no traffic: the first
  `GET /api/v1/health` took 1.46 s, and the next one 0.53 s (target < 10 s).
- **Per-instance state:** caches, quota counters and throttles live in each function
  instance (ARCHITECTURE §2.4).

The root `Dockerfile` still builds the whole app as one container (see "One container"
above) for local runs or any container host.

## Running the checks

Run all of these before every commit (rule.md §12); CI runs the same set.

```bash
cd backend
uv run ruff format --check --config pyproject.toml . ../api
uv run ruff check --config pyproject.toml . ../api   # ../api: the Vercel entry
uv run mypy truckwx/domain
uv run pytest --cov           # 100% branch coverage enforced on truckwx/domain
uv run pytest -m perf         # timing budgets (left out of the default run; CI runs them)

cd frontend
npm run typecheck
npm run lint
npm run format:check
npm test
npm run build && npm run check:bundle   # initial JS + CSS <= 250 KB gzip
npm run e2e                   # Playwright smoke test (run `npx playwright install chromium` once)
```

## Risk rules

The brief's wind, rain and snow thresholds and its load rules are encoded once, in
`backend/truckwx/domain/thresholds.py`, and applied by `backend/truckwx/domain/classify.py`.
The exact bands and boundary convention are in [rule.md §7](rule.md#7-domain-rules-risk-and-recommendation):

- Each band includes its lower bound and excludes its upper bound. The brief's "No Travel >"
  bounds for rain and snow are strict, so the top value itself is still Severe.
- Load rules use strict ">" as the brief writes them, so a load exactly at the stated weight
  does not escalate. A load rule only escalates wind; wind already at No Travel is never
  marked as load-escalated.
- A checkpoint's level is the maximum of its wind (after load rules), rain and snow levels.
  Every variable at that maximum is recorded as a driver. The checkpoint is marked
  load-escalated only when the load rule raised its overall level: wind at 40 mph with a
  42,000 lb load is Severe, but if rain is also Severe the checkpoint would be Severe without
  the load rule, so it is not marked.
- Wind is sustained 10 m wind; gusts are shown but not classified (A-01). Rain is liquid
  only; snow is judged by snowfall rate (A-02).

**Missing data (FR-11).** A checkpoint is UNKNOWN, never Low, when its forecast is missing.
If only some variables are missing, the checkpoint is No Travel when the known ones already
reach No Travel, and UNKNOWN otherwise, because a missing value could be worse. A value that
is not a finite number (NaN, infinity) or is negative is physically invalid and counts as
missing, so it can never produce a real level. UNKNOWN records its reason
(`forecast_unavailable` or `beyond_forecast_range`) and is excluded from the average-risk
score.

## Checkpoints, ETAs and forecast hours

The route math lives in `backend/truckwx/domain/` (`geometry.py`, `sampling.py`, `eta.py`,
`forecast.py`):

- **Distance along the road.** Cumulative haversine miles along the route polyline are
  scaled by `k = provider length / polyline length`, so the last mile marker is exactly the
  distance the routing provider reports. A `k` outside 1 ± 0.005 is flagged for logging and
  the route is still used.
- **Checkpoints** sit at miles `0, N, 2N, …` (N = 10, 25 or 50) and at the destination. A
  612 mi route at 25 mi gives 26 checkpoints (0, 25 … 600, 612). When the destination is
  within 0.01 mi of the last N-mile mark it replaces that mark instead of adding a
  near-duplicate, so the last checkpoint is always the destination.
- **Mile attribution (A-14).** Each checkpoint represents the road nearest to it: half the
  gap to the previous checkpoint plus half the gap to the next (half a gap at each end).
  The attributed miles of a route sum to its length, and the map colours route stretches
  with the same boundaries.
- **ETA** = departure + the provider's travel time to that point, interpolated between
  route vertices from the per-point travel times. No assumed average speed is used, and
  driving is continuous (no breaks or stops). The route's per-point times must end
  within 1 s of the provider's duration, so the last checkpoint's ETA is the arrival.
- **Time zones.** The domain computes and returns every datetime in UTC, so ETAs sort,
  subtract and add correctly across a DST change. The API converts them to the trip's
  zone only when it serializes a response.
- **Forecast hour (ADR-08).** A checkpoint uses the UTC hour slot `[H, H+1)` that contains
  its ETA. Open-Meteo stamps precipitation at `T` as the total over the hour ending at `T`,
  and wind speed at `T` as the instant, so for that slot:
  rain = `rain[H+1] + showers[H+1]` (liquid only), snow = `snowfall[H+1]`,
  wind = the larger of `wind[H]` and `wind[H+1]` (a safety tool should not under-read the
  hour the truck is driving), and gust = `gust[H+1]` (display only). If either slot end is
  outside the forecast series, the checkpoint is UNKNOWN (`beyond_forecast_range`).
  If one part of the wind or rain value is missing or invalid, the valid parts give a
  lower bound: it decides the checkpoint when it alone reaches No Travel (wind 60 mph at
  one end of the hour, or 1.5 in/hr of rain without showers), and otherwise the value
  counts as missing, because the missing part could be worse.

## Decisions

- **Repository layout** (rule.md §4): `backend/` (Django + DRF API), `frontend/` (React +
  TypeScript + Vite SPA, with build and check scripts in `frontend/scripts/`), `.githooks/`
  (tracked `commit-msg` hook), `.github/` (CI workflow), `stories/` (implementation stories),
  `rule.md`, `PRD.md`, `ARCHITECTURE.md` and this README.
- **Root `Dockerfile` and `.dockerignore`:** one image builds the SPA and runs Django, so the
  API and the SPA share one origin in one container. It is the local and portable option;
  the deployed app runs on Vercel (ARCHITECTURE §7.1).
- **Top-level `api/`, `vercel.json` and `.vercelignore`** (Vercel deploy, ADR-10): Vercel
  runs Python functions from `api/`, so `api/index.py` only imports Django from `backend/`,
  and `api/requirements.txt` is the pinned export of `backend/uv.lock`. `.vercelignore` keeps
  local `.env` files, virtualenvs and build output out of uploads. Railway (trial expired)
  and Hugging Face Docker Spaces (PRO required) were rejected.
- **SPA served from WhiteNoise's root:** the built `frontend/dist` is served at `/` with
  `WHITENOISE_ROOT` and precompressed with `python -m whitenoise.compress` at image build,
  instead of `collectstatic` (the app has no Django static files). Hashed `assets/*` files
  are cached as immutable; `index.html` is returned with `no-cache` for every non-API path.
- **No database:** the API is stateless, so `DATABASES` is empty and no auth or session apps
  are installed.
- **TypeScript 6.0, not 7:** typescript-eslint supports TypeScript below 6.1 only.
- **Health `version`:** the backend package version (`truckwx.__version__`), so no extra
  environment variable is needed.
