<p align="center">
  <img src="docs/screenshots/hero-banner.png" alt="Weather-Aware Truck Routing: compare truck routes by the weather each one meets at your ETA, with a 0–48 h risk heatmap along the corridor" width="100%">
</p>

# Weather-Aware Truck Routing

<p>
  <a href="https://github.com/786raees/weather-aware-truck-routing/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/786raees/weather-aware-truck-routing/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="https://truckwx.vercel.app"><img alt="Live demo" src="https://img.shields.io/badge/live-truckwx.vercel.app-2b5a85?style=flat&logo=vercel&logoColor=white"></a>
  <img alt="React 19" src="https://img.shields.io/badge/React-19-161b22?style=flat&logo=react&logoColor=61dafb">
  <img alt="TypeScript 6" src="https://img.shields.io/badge/TypeScript-6.0-161b22?style=flat&logo=typescript&logoColor=3178c6">
  <img alt="MapLibre GL" src="https://img.shields.io/badge/MapLibre_GL-WebGL2-161b22?style=flat&logo=maplibre&logoColor=white">
  <img alt="Django 5.2" src="https://img.shields.io/badge/Django-5.2_·_DRF-161b22?style=flat&logo=django&logoColor=white">
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-161b22?style=flat&logo=python&logoColor=ffd43b">
</p>

**Plan a US truck trip, compare up to three routes and see the forecast weather risk at the
truck's ETA along each one.** A Django REST API asks TomTom for distinct truck routes, samples
each one every 10, 25 or 50 miles, works out when the truck reaches each checkpoint and reads
the Open-Meteo forecast for that hour. Wind, rain and snow are classified against fixed
thresholds, with wind rules that tighten for heavy loads; routes are ranked by their No
Travel, Severe and High miles, and a WebGL2 heatmap shows how the risk moves across the
corridor over the next 48 hours. A React SPA and the API ship as one site on one origin.

**[Open the live app →](https://truckwx.vercel.app)** · [Tour](#tour) ·
[How it works](#how-it-works) · [Architecture](#architecture) · [Quick start](#quick-start)

> **Status.** The routing, assessment and heatmap APIs (STORY-03 to STORY-10), the WebGL2
> heatmap layer (STORY-11, on its dev harness), the app shell (STORY-12) and the trip form
> (STORY-13) are on `main`. Submitting the form does not search yet: the search flow, route
> results and the in-app timeline come next ([Roadmap](#roadmap)).
> Design details: [ARCHITECTURE.md](ARCHITECTURE.md); requirements: [PRD.md](PRD.md);
> project rules: [rule.md](rule.md).

## Tour

The app screenshots are from a production build of `main` at 1440 × 900 with live place
search; the heatmap is the STORY-11 layer on its dev harness, drawing a recorded corridor
with a synthetic storm.

### Plan a trip on one screen

![Desktop layout: the trip planner panel with Dallas, TX to Denver, CO filled in, the muted US map beside it and the forecast timeline underneath, with four numbered callouts](docs/screenshots/desktop-overview.png)

### The trip form

Every field explains its rules; only resolved places and a valid departure instant get
through.

![The trip form with seven numbered callouts: origin, destination and swap, departure date and time in the origin's time zone, the day and zone line, load weight with its wind load rules, the checkpoint interval and Find routes](docs/screenshots/trip-form-fields.png)

![Place search open on "denver" with four suggestions (Denver CO, IA, PA, IN), the first highlighted, and five callouts on how suggestions work](docs/screenshots/place-autocomplete.png)

![Validation errors for the same origin and destination, a departure outside the 48-hour window, a 95,000 lb load and a 2:30 AM time that does not exist on the spring-forward night](docs/screenshots/form-validation.png)

### The corridor heatmap

![The heatmap dev harness at departure plus 10 hours: a No Travel storm band with dots crosses the Dallas to Denver corridor, an Unknown node is hatched, and six callouts explain the field and the harness controls](docs/screenshots/heatmap-corridor.png)

![Close-up of the heatmap between Raton Pass and Amarillo showing No Travel dots, the Unknown hatch, the blend band between nodes and the hover readout of 56.0 mph wind](docs/screenshots/heatmap-closeup.png)

### Every screen size, every input method

![The app on a 768 px tablet with a floating panel, a 360 px phone with the bottom sheet at its peek, and the same phone with the sheet expanded](docs/screenshots/responsive-layouts.png)

![Keyboard focus ring on the checkpoint interval, the notice shown without WebGL2, and the Basemap unavailable banner with Retry](docs/screenshots/accessibility-fallbacks.png)

## How it works

1. **Places.** Origin and destination come from Geoapify place search, kept to the lower 48;
   each carries its IANA time zone, and the departure is read in the origin's zone.
2. **Routes.** TomTom computes up to three distinct truck routes (A, B, C by travel time) for
   a fully loaded 80,000 lb tractor-trailer, aiming at a 2.7 s budget.
3. **Checkpoints.** Each route gets a checkpoint every 10, 25 or 50 miles plus the destination;
   the ETA at each is departure + TomTom's travel time to that point.
4. **Weather at the ETA.** The forecast hour containing each ETA is read from Open-Meteo
   (cached 30 min) and classified. A checkpoint's level is the worst of wind (after the load
   rules), rain and snow; missing data is **Unknown**, never Low.
5. **Decision.** Miles per level are summed per route, routes are ranked, and a fixed-template
   explanation says why the winner won.
6. **Heatmap.** Lattice nodes within 30 mi of the routes are classified for all 49 hours
   (0–48 h) and drawn as one WebGL2 layer; scrubbing the hour changes one shader uniform.

### Risk levels

Each band includes its lower bound and excludes its upper bound, except that the brief's strict
"No Travel >" for rain and snow keeps the top value itself in Severe.

| Level | Wind (mph) | Rain (in/hr) | Snow (in/hr) |
|---|---|---|---|
| ![Low](https://img.shields.io/badge/-Low-b46d0f?style=flat-square) | < 25 | < 0.10 | < 0.5 |
| ![Moderate](https://img.shields.io/badge/-Moderate-973e16?style=flat-square) | 25 – < 35 | 0.10 – < 0.25 | 0.5 – < 1.0 |
| ![High](https://img.shields.io/badge/-High-740604?style=flat-square) | 35 – < 45 | 0.25 – < 0.50 | 1.0 – < 2.0 |
| ![Severe](https://img.shields.io/badge/-Severe-4a002a?style=flat-square) | 45 – < 55 | 0.50 – 1.00 | 2.0 – 3.0 |
| ![No Travel](https://img.shields.io/badge/-No_Travel-010055?style=flat-square) | ≥ 55 | > 1.00 | > 3.0 |
| ![Unknown](https://img.shields.io/badge/-Unknown-71777d?style=flat-square) | forecast missing or beyond its range | | |

Wind is the sustained 10 m wind (gusts are shown, not classified); rain is liquid only; snow
is the snowfall rate.

### Load rules

The cargo weight only escalates wind, with strict ">" as the brief writes it: a load of exactly
30,000 or 40,000 lb does not escalate.

| Wind | Cargo load | Result |
|---|---|---|
| ≥ 55 mph | any | No Travel |
| 45 – < 55 mph | > 30,000 lb | No Travel (instead of Severe) |
| 35 – < 45 mph | > 40,000 lb | Severe (instead of High) |

The load never changes the routes, which are always computed for an 80,000 lb gross truck, so
a load change only re-scores the risk.

### Recommendation order

Routes are sorted by these keys in order; the first key on which the winner beats a route is
the reason given for it.

0. Any forecast at all: a route with every checkpoint Unknown sorts last.
1. Fewest **No Travel** miles.
2. Fewest **Severe** miles.
3. Fewest **High** miles.
4. Lowest average risk (mile-weighted, Low 0 … No Travel 4, known miles only).
5. Shortest travel time; a full tie keeps A, B, C order.

The best route is **Recommended** when it has no No Travel miles and **Least risk** when it
has some; with no forecast anywhere the recommendation is **withheld**. It is marked low
confidence when any route has more than 10.0% of its miles Unknown. The details are under
[Route summary and recommendation](#route-summary-and-recommendation).

## Architecture

```mermaid
flowchart LR
  UI["<b>React 19 SPA</b><br/>trip form · MapLibre map<br/>WebGL2 heatmap layer"]
  API["<b>Django REST API</b><br/>/api/v1 · same origin<br/>views → services → domain"]
  G["<b>Geoapify</b><br/>place search"]
  T["<b>TomTom</b><br/>truck routing"]
  O["<b>Open-Meteo</b><br/>hourly forecast"]
  UI -- "GET /places" --> API
  UI -. "POST /routes, /assessments, /heatmap" .-> API
  API --> G
  API --> T
  API --> O
  classDef app fill:#ffffff,stroke:#2b5a85,stroke-width:1.5px,color:#161b22
  classDef ext fill:#f4f5f7,stroke:#7b8490,color:#161b22
  class UI,API app
  class G,T,O ext
```

The API keeps its layers apart: views and serializers validate, services orchestrate, the
pure domain package classifies, samples and ranks (no I/O, 100% branch coverage), and one
client per upstream owns timeouts, retries and caching. The browser holds the route set and
sends it back for re-scoring, so a load or interval change never calls TomTom again (its terms
forbid shared caching); the heatmap arrives as base64 typed arrays that a Web Worker decodes
for the WebGL2 layer. The dotted edge is built on the API side and wired into the app by the
search flow (STORY-14).

## Roadmap

- [x] Risk domain, routing, assessment and heatmap APIs (STORY-03 to STORY-10)
- [x] WebGL2 heatmap layer and dev harness (STORY-11)
- [x] App shell, responsive layouts and map (STORY-12)
- [x] Trip form: places, departure, load and interval (STORY-13)
- [ ] Search flow: routes, assessments and heatmap from the form (STORY-14)
- [ ] Routes and checkpoints on the map (STORY-15)
- [ ] Results panel: route cards, recommendation and explanation (STORY-16)
- [ ] Forecast timeline driving the heatmap in the app (STORY-17)
- [ ] Hardening, recorded demo scenario and walkthrough (STORY-18 to STORY-20)

---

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
| `OPEN_METEO_API_KEY` | backend | No | *(empty)* | Paid Open-Meteo key: switches to `customer-api.open-meteo.com` and turns off the free-tier quota guard; empty uses the free endpoint |
| `TOMTOM_BASE_URL` | backend | No | `https://api.tomtom.com` | TomTom API base URL |
| `GEOAPIFY_BASE_URL` | backend | No | `https://api.geoapify.com` | Geoapify API base URL |
| `OPEN_METEO_BASE_URL` | backend | No | `https://api.open-meteo.com` | Open-Meteo API base URL (free endpoint; ignored when `OPEN_METEO_API_KEY` is set) |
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
  payload is under Vercel's 500 MB Python limit (196.0 MB now). On `main` it then runs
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
DJANGO_SETTINGS_MODULE=tests.settings uv run python manage.py export_api_fixtures --check

cd frontend
npm run typecheck
npm run lint
npm run format:check
npm test
npm run build && npm run check:bundle   # initial JS + CSS <= 250 KB gzip
npm run check:bundle:harness  # builds the harness; fails unless maplibre-gl loads lazily
npm run e2e                   # Playwright: shell (layouts, keyboard, axe, fallbacks) + heatmap
npm run perf:slider           # heatmap long tasks in headed Chrome (see "Heatmap layer")
npm run lhci                  # Lighthouse CI, desktop preset: Accessibility >= 95; Performance >= 90 (>= 80 in CI)
```

`npm run e2e` needs `npx playwright install chromium` once. It serves the basemap style from
`frontend/e2e/fixtures/`, so it makes no network calls. `npm run lhci` builds the app and runs
Lighthouse three times on Playwright's Chromium against `dist/`, with the real OpenFreeMap
basemap; reports are written to `frontend/lhci-report/` (never uploaded).

### Lighthouse and the GPU

CI runners have no GPU. Chrome there draws the WebGL map with SwiftShader on the CPU and reads
the canvas back every frame, which adds about 300 ms of blocking time that no real user or
grader sees. So in CI (`CI` set) Performance is a regression guard at 0.80, and Accessibility
stays a hard gate at 0.95. The binding Performance check (rule.md §10, NFR-P7, STORY-12 AC 2)
is the same `npm run lhci` run on a machine with a GPU: outside CI it asserts 0.90 and passes
`--enable-gpu`, because headless Chrome otherwise falls back to SwiftShader even when a GPU is
present. SwiftShader stays allowed as a fallback, so a machine without a usable GPU scores low
rather than measuring the no-WebGL notice. Lighthouse's desktop preset does not scale for CPU
speed, so a slow or busy machine also scores low; the result is recorded with its benchmark
index in the story file. STORY-18 re-checks it against production.

On an ordinary laptop GPU (Intel, ANGLE Direct3D11) the remaining cost is MapLibre's own
start-up: creating the WebGL2 context, parsing the style, and compiling one shader program per
layer type, each a single synchronous call. Three changes cut what the app controls: the
dashed disputed-boundary layer starts at zoom 5 (one shader fewer at S1, which renders
byte-identical without it), style validation is skipped for the style `muteBasemap` produces,
and basemap lines, label text and icons are revealed one frame apart after `load`
(`src/map/basemapStages.ts`), so their shaders compile in separate 100–220 ms tasks instead
of one 460–600 ms task. In an alternating A/B on a busy laptop this cut the blocking time
after first paint from 639 ms to 395 ms (median of 5). The Lighthouse median there stayed at
0.68–0.70, because every remaining task is a single call inside MapLibre or Chrome; the
attribution and numbers are in the STORY-12 AC 2 record.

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

## External APIs

### Open-Meteo (weather)

`backend/truckwx/clients/open_meteo.py` and `backend/truckwx/services/weather.py`.

- **Request.** One form-encoded `POST /v1/forecast` per chunk of up to 100 points, asking for
  `wind_speed_10m, wind_gusts_10m, rain, showers, snowfall` in mph and inches, hourly, in
  UTC, for 8 days (192 hours). The client checks `hourly_units` on every response (Open-Meteo
  labels mph as `mp/h`); any other unit is a bad response, never a silent conversion. Null,
  negative or non-numeric values become missing (NaN), so classification makes them
  UNKNOWN, never 0.
- **Cost.** Open-Meteo bills by location: every point in a request costs one call, so a
  100-point request costs 100 calls. A cold 1,000 mi search (about 124 checkpoints plus
  about 260 heatmap nodes) costs about 384 calls.
- **Free-tier limits** (per IP): 600 calls a minute, 5,000 an hour, 10,000 a day, and a 429
  above 5 concurrent requests. That allows about 25 fully cold reference searches a day;
  warm or overlapping searches cost 0 calls.
- **Quota guard.** Before a chunk is sent, its calls are counted against all three windows.
  Checkpoints may fill each window up to 90% (a 10% safety margin); the heatmap stops at
  70% and must also leave free the calls its own search's checkpoints still need, so it
  never makes them UNKNOWN (see "Heatmap"). A refused chunk is not sent and its points come
  back as `Failure("quota")`: UNKNOWN checkpoints for `/assessments`, UNKNOWN nodes for
  `/heatmap`. A paid key has no window caps, so the guard is off when `OPEN_METEO_API_KEY`
  is set.
- **Cache.** One entry per point rounded to 0.01° (about 1 km, finer than any model grid
  Open-Meteo blends): key `wx:v1:{lat:.2f},{lon:.2f}`, value the full 8-day series stored as
  float32 arrays (about 4 KB), TTL 30 minutes. Duplicate points in a request are fetched
  once; failures are never cached.
- **Concurrency and failures.** Chunks run on a 3-worker pool behind a 3-slot semaphore
  shared by every request in the process, below Open-Meteo's 5-concurrent limit. Each
  request has explicit timeouts (connect 5 s, read 15 s, both capped to what is left of
  the 25 s search deadline; the whole attempt, from the name lookup through every address
  tried to the last byte of the body, must end in that time too, so a stalled resolver or
  an upstream that drips its headers or body a byte at a time cannot hold a request open)
  and at most one retry, for a timeout, a 5xx, or a 429 whose `Retry-After` is at most
  2 s. A lookup given up on keeps one of 4 worker threads until the resolver answers (one
  still queued is cancelled); while 4 lookups are stalled, lookups for every upstream
  (Open-Meteo, TomTom, Geoapify) wait, within their own budgets. A chunk that still fails
  marks only its own points as `Failure("forecast_unavailable")` (`"quota"` for a 429);
  those checkpoints become UNKNOWN and the search still succeeds. The one exception is the
  25 s search deadline: when it runs out, before a call or while one is waiting, the whole
  request fails with `SearchDeadlineExceeded` (a 504), even if the chunk's own error was a
  timeout.
- **Per instance (known limit).** The cache, quota counters and the 3 request slots live in
  process memory. Production runs on Vercel serverless functions, so each function instance
  has its own: a new instance starts with an empty cache, and with N warm instances the
  quota guard can let through up to N times its share. Two or more busy instances can also
  have 6 or more Open-Meteo requests in flight, above its 5-concurrent limit; the extra
  requests get a 429, which turns only their chunk into `Failure("quota")` (UNKNOWN
  checkpoints). At demo traffic one warm instance usually serves every request; a shared
  store (e.g. Redis) is the upgrade if exact limits are ever needed (ARCHITECTURE §2.4).
- **Terms.** Open-Meteo's free API is for non-commercial use. This is a public portfolio and
  assessment demo with no ads, subscriptions or revenue, which fits the examples Open-Meteo
  gives; that is our reading of the terms, not a ruling from Open-Meteo. Commercial use
  needs a paid key (`OPEN_METEO_API_KEY`). Data is CC BY 4.0: "Weather data by
  Open-Meteo.com".

### Geoapify (place search)

`backend/truckwx/clients/geoapify.py` and `backend/truckwx/services/places.py`, served as
`GET /api/v1/places?q=` (3–100 characters after trimming).

- **Request.** `GET /v1/geocode/autocomplete` with `filter=countrycode:us`, `limit=8` and
  `format=json`. The lower 48 (A-08) is enforced in the client, which keeps at most 5
  results inside `-124.85,24.40` to `-66.88,49.39` and drops Hawaii, Alaska and anything
  outside the US. The rectangle is not sent upstream: measured on 2026-12-06, adding
  `|rect:…` to the filter made Geoapify take 8–10 s on street addresses ("100 main st"
  9.6 s, "250 main st" 8.9 s) against about 1 s without it, and it made no other query
  faster. Asking for 8 leaves room for the results dropped here, at the same cost.
- **States.** Whole states and countries (`result_type` `state`/`country`) are dropped: a
  centroid is no trip end. Geoapify can answer a state's name with the state alone
  ("nevada"), so when a state crowded out the places (fewer than 5 left) the client asks
  again with `type=city` and offers the places of that name (Nevada City, CA), keeping only
  cities whose name holds the whole query ("new mexico" gets no places, not "New, KY").
  That costs a second credit, only for such queries; a search makes at most two calls.
  A malformed result is skipped and logged; only a malformed answer as a whole is a 502.
- **Labels.** Geoapify's `formatted` can lead with a township or name the enclosing town,
  so a city, suburb or district is labelled `{name}, {state}, USA` ("Chicago, IL, USA"), a
  county `{name} County, {state}, USA` ("Dallas County, TX, USA", next to the city "Dallas,
  TX, USA"), and an address or point of interest `{first address line}, {city}, {state},
  USA`. Suburbs and districts use `name` unless it is their city (Brooklyn's `name` is "New
  York"), then their own `suburb` or `district` field ("West Virginia Park, MI, USA", whose
  `suburb` is the wider "New Center"). A place listed twice is offered once; same-named
  results get the county (towns), the street (points of interest) or the postcode
  (addresses) to tell them apart.
- **Timezone.** Each result gets its IANA zone (`America/Chicago`) from `timezonefinder`,
  offline and keyless, with full-resolution zone boundaries; El Paso is `America/Denver`
  and Phoenix `America/Phoenix`. The finder loads its data once per process (about 1 s).
  Known limit: a US place within a few hundred metres of the border can get the zone
  across it (`America/Vancouver` for a town on the Washington line).
- **Key.** `GEOAPIFY_API_KEY`, backend only. Geoapify takes it in the query string and
  httpx logs request URLs at INFO, so the `httpx` and `httpcore` loggers are capped at
  WARNING; upstream error messages never include the URL or the response body.
- **Free-plan limits:** 3,000 credits a day (one autocomplete request costs one credit),
  up to 5 requests a second, no card. Answers are cached for 24 hours under the
  normalised query (case and extra spaces ignored, key `geo:v1:{sha1}`), so a repeated
  query costs nothing; failures are not cached. An upstream 429 becomes our `503
  upstream_quota_exhausted` with `Retry-After`.
- **Time budget.** A place search gets 10 s, not the 25 s search deadline, and each attempt
  at most 8 s on the wall clock, from the name lookup to the last byte: Geoapify's slowest
  measured answer, a bare street address ("1600 pennsylvania"), takes 6.6–7.6 s with any
  filter. A Geoapify that hangs answers `504 upstream_timeout` with `{"upstream":
  "geocoding"}` and "Place search is unavailable. Try again." (FR-01) within those 10 s.
- **Attribution.** The free plan requires a visible "Powered by Geoapify" link where the
  results are shown, and the data needs "© OpenStreetMap contributors". The frontend shows
  both next to the place search (STORY-13).

### TomTom (routing)

`backend/truckwx/clients/tomtom.py` and `backend/truckwx/services/routes.py`, served as
`POST /api/v1/routes` with `{"origin": {"lat", "lon", "label"?}, "destination": {…}}`.

- **Truck profile (A-18, ARCHITECTURE C-3).** Every route is computed for a fully loaded
  tractor-trailer: 80,000 lb gross (`vehicleWeight=36287` kg), 53 ft trailer combination
  (72 ft × 8 ft 6 in × 13 ft 6 in, assumption A-20), `vehicleCommercial=true`, `traffic=false`. The user's
  cargo weight never changes the routes, so a load change only re-scores risk; the response
  says so in `profile: {"mode": "truck", "gross_weight_lb": 80000}`.
- **Truck dimensions are an assumption (PRD A-20).** Source: FHWA, *Federal Size Regulations
  for Commercial Motor Vehicles* (FHWA-HOP-04-022). Width 8 ft 6 in is the federal 102 in
  limit. Height 13 ft 6 in is the lowest common state limit (there is no federal one), so
  routes avoid every bridge a legal truck might not clear. A 53 ft semitrailer runs without a
  permit in most states. Overall length has no federal limit for a tractor-semitrailer; 72 ft
  is our estimate for a sleeper tractor plus a 53 ft trailer.
- **Request.** `GET /routing/1/calculateRoute/{origin}:{destination}/json` with
  `maxAlternatives=2` (or `0` for route A alone), the polyline, per-point travel times
  (`extendedRouteRepresentation=travelTime`) and road numbers
  (`sectionType=importantRoadStretch`), with `avoid=borderCrossings` and `avoid=ferries`,
  and the countries and ferries on each route (`sectionType=country`,
  `sectionType=ferry`). TomTom lists travel times only where they are not linear between
  neighbours; the client fills each vertex in between by distance along the road, so every
  vertex has its time from the origin (`cum_s`), ending at the route's duration.
- **Three distinct routes (FR-06).** Candidates slower than 1.5× the fastest are dropped.
  Two routes are the same route when more than 90% of the length of either one lies
  within 0.1 mi of the other (both are sampled every 0.1 mi); the slower one is dropped.
  The survivors are labelled A, B, C by ascending travel time, each with the two road
  numbers it uses for the most miles, in driving order (`["US-287 N", "I-25 N"]`).
- **A 2.7 s budget (ARCHITECTURE ADR-13).** TomTom took 2.3–6.6 s to compute two
  alternatives on 2026-12-06, but about 1 s for one route, and NFR-P3 asks for 3 s. So
  four calls start at once: route A alone, route A with two alternatives, and one route
  each through a via-point left and right of the origin–destination midpoint, offset by
  20% of the straight-line distance (at least 40 mi, at most 200 mi). If the alternatives
  are back within `ROUTES_BUDGET_S` = 2.7 s they are the answer (TomTom's own alternatives
  are the better routes), topped up from the via routes when short. Otherwise the answer
  at 2.7 s is route A plus the distinct via routes already back. Calls not back in time
  are dropped, never waited for, and not prepared once the search has answered; if route A
  itself is late, the first main call to answer is used. One route is no comparison,
  though: with fewer than 2 distinct routes at the budget, the calls still in flight are
  waited for until there are 2, the alternatives answer, or `ROUTES_GRACE_CAP_S` = 4.5 s.
  That cap ends every search: with no main route by then the via routes back are the
  answer, and with no route kept while a main call is still out it is
  `504 upstream_timeout` (`upstream: routing`) at about 4.5 s, whatever the via calls
  returned. The trade-off: when TomTom is slow, a search returns fewer routes more often
  (with the "found in time" notice), but it never waits for TomTom past 4.5 s. Live on
  2026-12-06 (in-process, laptop outside the US; Notice or error is the code):

  | Trip | Routes | Notice or error | Server (s) |
  |---|---|---|---|
  | Dallas TX → Denver CO | 2 | `fewer_routes_in_time` | 2.98 |
  | Chicago IL → Atlanta GA | 3 | - | 2.74 |
  | Los Angeles CA → Phoenix AZ | 3 | - | 2.63 |
  | Denver CO → Chicago IL | 2 | `fewer_routes_in_time` | 2.74 |
  | Seattle WA → Salt Lake City UT | 3 | - | 3.98 |
  | Brownsville TX → Laredo TX | 3 | - | 0.95 |
  | El Paso TX → San Diego CA | 2 | `fewer_routes` | 1.90 |
  | Detroit MI → Buffalo NY | 3 | - | 2.96 |

  Median 2.74 s over the five reference trips and over all eight; max 3.98 s.
  `scripts/measure_routes.py` prints this table for the five reference trips.
- **Via-point retry (A-17).** If fewer than 3 remain once all four calls are back, one
  side whose via route was dropped, had no route or failed is retried once at 25% of the
  distance (at least 80 mi, at most 300 mi, so always further out): a side that failed
  goes before one that only found a duplicate. It only starts if the budget still has as
  long left as the first round took.
- **Errors.** A search fails only when no route was kept. Any route kept (route A, the
  alternatives or a via route) is answered, with the "found in time" notice when a call
  failed, was cut off or is still out; a failed via side never fails a search that has a
  route. With none kept: a main call still out at the cap is `504 upstream_timeout`;
  every call failing is route A's own error (`502`, or `503` with `Retry-After` for a
  429); a no-route answer from either main call is `422 no_route` at once.
- **At most 5 TomTom requests a search (NFR-R5).** The cap counts HTTP requests, the
  shared client's retries included. The four first calls leave one spare request: route
  A's own retry (timeout, 5xx, or 429 with `Retry-After` ≤ 2 s) or the via retry,
  whichever asks first. The alternatives and via calls are never retried by the client.
- **Fewer than 3 routes.** The response carries a notice; a duplicate is never shown to
  fill the count. `{"code": "fewer_routes", "message": "Only 2 distinct routes exist
  between these places."}` only when every call answered (the alternatives were used and
  both via-points and any retry are back, with no failed side). Otherwise, with a call
  still out, dropped at the budget or the cap, or failed, it is `{"code":
  "fewer_routes_in_time", "message": "Showing the 2 routes found in time; more may
  exist."}`.
- **US only, no ferries (A-08).** `avoid=borderCrossings` keeps the main call in the US
  (live, without it Brownsville TX → Laredo TX got a route on MEX-2 through Matamoros). It
  cannot help a via-point that lands across the border, though: south of El Paso or north
  of Detroit the via route has to cross. And `avoid=ferries` is only a preference: live,
  Isle Royale →
  Duluth still came back over the ferry. So the client drops every route that has a ferry
  section, a non-US country section, no country section at all, or leaves the lower-48
  rectangle; Isle Royale → Duluth is now `422 no_route` (checked live 2026-12-06). A via try
  whose route is dropped counts as a failed try (the retry goes further out); if every
  route of the main call were dropped it would be `422 no_route`. Checked live on
  2026-12-06: Brownsville → Laredo 3 routes, El Paso → San Diego 2 (a third is over 1.5×
  the fastest), Detroit → Buffalo 3, every one in the US; each trip had one or two via
  routes through Mexico or Canada dropped.
- **Payload.** Each route is simplified with Ramer-Douglas-Peucker at 30 m, keeping each
  kept vertex's time; coordinates are `[lon, lat]` at 5 decimals. On the five reference
  trips a route had 280 (374 mi) to 1,423 (1,020 mi) vertices, and a three-route response
  was 35–95 KB, 12–33 KB gzipped. A test holds a 1,000 mi route to at most 4,000.
- **Validation.** `lat` and `lon` must be JSON numbers (`"39.0"` or `true` is
  `400 invalid_input`, "Must be a number."). Both places must be inside the lower-48
  rectangle (`400 invalid_input` on the field) and at least 1 mi apart (`400 same_place`). No drivable route (TomTom's
  `NO_ROUTE_FOUND`, or `MAP_MATCHING_FAILURE` for a point far from any road) is
  `422 no_route`, "No drivable route between these places.". A routing timeout is
  `504 upstream_timeout`, a 5xx or unexpected answer `502 upstream_unavailable`, a 429
  `503 upstream_quota_exhausted` with `Retry-After`, all with `details.upstream: "routing"`.
- **Route set sent back.** `/assessments` and `/heatmap` take the route set in their body
  (ADR-04). `RouteSetSerializer` checks it: 1–3 routes with unique ids A/B/C, 2–10,000
  vertices each, `cum_s` parallel to `coordinates`, starting at 0, never decreasing and
  ending within 1 s of `duration_s`. Every JSON request body is capped at 2 MB
  (`413 body_too_large`, checked before parsing); a full route set is about 1.2 MB at most.
- **Key.** `TOMTOM_API_KEY`, backend only. TomTom takes it in the query string, so it is
  kept out of logs the same way as the Geoapify key, and tests check it never reaches a
  response or a log line.
- **Limits** (TomTom pricing and QPS pages, checked 2026-12-06): the free tier allows
  20,000 Routing requests a month (about 666 a day) and 5 requests a second, no card. A
  search costs 4 requests (route A, alternatives, two via-points), at most 5 with route
  A's retry or the via retry, so the free tier covers about 166 searches a day (PRD
  NFR-R5, amended). A paid TomTom plan needs no code change, only a different
  `TOMTOM_API_KEY`. Two searches in the same second can exceed 5 requests a second; route
  A's call retries the 429 once on the spare request. Our own per-IP limit
  for `/routes` is 30 per 10 minutes.
- **Terms.** Our reading of TomTom's terms (§11.4): results may not be cached on a server to
  serve several users. So nothing caches routes on the server: two identical searches make
  two TomTom calls. The browser keeps the route set it was given and sends it back for
  re-scoring, so a load or interval change never calls TomTom again. For the same reason
  the test fixtures are hand-built in TomTom's response format with synthetic geometry,
  never recorded results. Attribution: "Routing © TomTom" (`attribution` in the response).
- **Latency** (measured 2026-12-06 from a laptop outside the US). TomTom takes 2.3–6.6 s to
  compute a 700–1,000 mi truck route with two alternatives, about 1 s for one route, and
  1–2.5 s for one through a via-point. Our processing (decoding, overlap checks,
  simplification) of a Denver–Chicago-sized answer takes about 0.3 s on CI; a `perf` test
  holds the best of 10 runs under 1.5 s. Server-side `/routes` p50 over the five reference
  trips was 2.72–2.77 s with the 2.7 s budget (each worker prepares its routes while the
  request waits, so little is left to do at the budget), against 4.1–5.2 s when the
  search waited for TomTom's alternatives (NFR-P3 asks for 3 s). To measure it, `/routes` sends `Server-Timing: app;dur=<ms>` (server time
  without the network) and `backend/scripts/measure_routes.py` runs the five trips:
  `uv run python scripts/measure_routes.py --base-url https://truckwx.vercel.app` against a
  deployment, or in-process with `TOMTOM_API_KEY` set in the environment.

## API errors and rate limits

Every error response has one shape (rule.md §6):
`{"error": {"code": "<snake_case>", "message": "<user-facing>", "details": {…}}}`, with
`details` only where a row needs it (ARCHITECTURE §2.5). DRF's own errors use it too, for
example `405 method_not_allowed`. Invalid input is `400 invalid_input` with
`details.fields`; an origin less than 1 mi from the destination is `400 same_place`; a
JSON body over 2 MB is `413 body_too_large`; a trip with no drivable route is
`422 no_route`; an upstream timeout is `504 upstream_timeout`, an upstream 5xx or bad
answer `502 upstream_unavailable`, an upstream 429 `503 upstream_quota_exhausted` (each with
`details.upstream`; the upstream's wait is passed on, at most 3600 s). Only a bug is a `500 internal_error`: its `details.request_id` is logged
with the stack trace, which never reaches the client.

Per-client-IP limits (NFR-R4) answer `429 rate_limited` with `details.retry_after_s` and a
`Retry-After` header:

| Scope | Endpoints | Limit |
|---|---|---|
| `places` | `/places` | 300 per 10 minutes |
| `routes` | `/routes` | 30 per 10 minutes |
| `scoring` | `/assessments` and `/heatmap`, counted together | 240 per 10 minutes |

- **Client IP.** DRF's `NUM_PROXIES=1` takes the last `X-Forwarded-For` address, the one
  the hosting proxy sets, so addresses a client puts in front are ignored. Without a proxy
  in front (a local container), the client controls that header and can pick its own
  address, so the limits only hold behind the proxy.
- **Per instance.** The request history lives in the process cache, like the place and
  weather caches. Each server instance counts on its own and starts empty: with several
  warm instances a client can make up to that many times the limit, and a new instance
  forgets earlier requests. At demo traffic one instance serves most requests; a shared
  store (e.g. Redis) is the upgrade if exact limits are needed.

## Route summary and recommendation

The decision logic lives in `backend/truckwx/domain/` (`summary.py`, `recommend.py`,
`explain.py`):

- **Summary (FR-12).** Each checkpoint stands for its attributed miles, so the miles per
  level (No Travel, Severe, High, Moderate, Low and UNKNOWN) add up to the route length.
  Average risk is the mile-weighted mean of the scores LOW 0 … NO_TRAVEL 4 over known
  miles only (A-15), and is undefined when no mile is known. The summary also gives the
  worst level with the mile and ETA where it first occurs, weather coverage (share of miles
  that are not UNKNOWN), and the No Travel stretches: runs of adjacent No Travel
  checkpoints with the road they own (their attribution boundaries), an ETA window from the
  first to the last checkpoint ETA of the run (not interpolated to the stretch ends), the
  variables that caused them and whether a load rule did.
- **Ranking (FR-13, rule.md §7, A-16).** Routes are sorted by
  `(no forecast, No Travel mi, Severe mi, High mi, average risk, travel time, label)`.
  Miles compare at 0.1 mi and average risk at 0.01, the precision they are shown at, so
  floating-point noise cannot decide; travel time compares in seconds, and a full tie keeps
  A/B/C order. Nonzero miles never show or compare as zero: any amount below 0.1 mi counts
  as 0.1 mi (`shown_mi`), so a route with even one No Travel checkpoint ranks behind a
  clean route on the No Travel key.
  The first field on which the winner beats another route is that route's deciding key.
- **UNKNOWN miles (A-16, ARCHITECTURE R5)** count in no mile or average field. A route
  with no known mile at all leads with the "no forecast" field, so it sorts after every
  route that has any forecast, even one with No Travel or Severe miles: its zero risky
  miles are not evidence that it is safe. Its explanation says only that it has no
  forecast and how its travel time compares, never a weather comparison. A route with some
  known miles ranks on them, so two safeguards apply: the recommendation is marked **low
  confidence** when any route shows more than 10.0% UNKNOWN miles, and the explanation
  always says so when the winner has a larger share of miles without forecast than any
  other route. Each route has one shown UNKNOWN percentage, at 0.1%, used everywhere: on
  the card, in the coverage sentence, between routes and for the low-confidence flag
  (10.04% shows as 10.0% and is not low confidence; 10.05% shows as 10.1% and is). It
  follows the rule for miles: 0% only when exactly 0 and 100% only when exactly 100, so a
  nonzero share shows at least 0.1% and a partial one at most 99.9%: 10.46% against 9.4%
  reads "Route B has 10.5% of miles without forecast (Route A: 9.4%)." When the
  best-covered other routes tie at the shown value (2.04% and 2% both show 2%), the
  sentence names the higher-ranked one.
- **States.** *Recommended* when the best-ranked route has no No Travel miles. *Least
  risk* when it has some, judged on the same shown value that ranks them (a destination
  checkpoint owning 0.04 mi shows as 0.1 mi, so it counts): a route with No Travel miles is
  never called Recommended, even when a route without forecast ranks below it. The
  headline then starts "No route is safe to drive at this departure time.", or, when some
  route has no forecast, "No route with a forecast is clear of No Travel conditions at this
  departure time.", which claims nothing about that route. *Withheld* when every checkpoint
  of every route is UNKNOWN: "Weather unavailable — routes shown by travel time only.", in
  travel-time order.
- **Explanation (FR-14).** Fixed templates, no generated prose: a headline naming the
  deciding key against the runner-up (a route without forecast is named only in its own
  reason line, never in the headline), one reason per other route in rank order (at most
  three) with its numbers, where and when its risk first occurs and what caused it
  ("wind with the load rule", "rain and snow"), and the time trade-off,
  then the coverage reason (never dropped by the limit) and the basis ("Based on 25-mi
  checkpoints and a 42,000 lb load."). Numbers are the summary values the route cards show
  (miles 0.1, average risk 0.01, whole minutes, coverage percentages), and times are shown
  in the trip's time zone with its abbreviation ("Tue 3:10 PM CST").
- **Rounding.** Every rounded value is rounded half up by one helper, `round_half_up` in
  `summary.py` (150 s is 3 min, 18.25% is 18.3%, an average of 0.125 is 0.13), not by
  Python's `round()`, which sends halves to the even digit. Travel time is compared in
  raw seconds.

## Assessments (`POST /api/v1/assessments`)

`backend/truckwx/services/assessment.py` scores the route set the browser sends back:
sample → ETA → forecast hour → classify → summarise → rank → explain (ARCHITECTURE §3.4).

- **Request.** `{"routes": [...], "departure_at", "timezone", "load_lb", "interval_mi",
  "scenario"}`. `routes` is the `/routes` answer's list unchanged (A, B, C in that order,
  since the explanation names routes by position). `departure_at` is an ISO 8601 instant
  with its offset (a naive time is refused) from 15 min ago to 48 h ahead (A-05);
  `timezone` an IANA `America/*` zone name (the origin's, A-12; every lower-48 origin is in
  one, so `UTC`, `Etc/GMT+5` or `Pacific/Honolulu` is refused); `load_lb` a JSON integer
  0–80,000;
  `interval_mi` 10, 25 or 50; `scenario` only `null` until the recorded scenario exists
  (STORY-19). Anything else is `400 invalid_input` with field errors; a body over 2 MB is
  `413 body_too_large` (our parser checks `Content-Length` before DRF reads anything).
- **Re-scoring.** The routing API is never called: a load or interval change sends the same
  route set again. A load change is answered from the weather cache (no Open-Meteo call);
  an interval change fetches only the new checkpoint positions.
- **Response.** `basis`, then per route a `summary` (length, duration, departure and
  arrival, miles per level, average risk, coverage, worst level with mile and time, No
  Travel stretches with mile range, ETA window, `causes` and `load_rule`, and `badges`:
  `RECOMMENDED` or `LEAST_RISK` for the best-ranked route, `NO_TRAVEL` for any route with
  No Travel miles) and its `checkpoints` (mile, attributed miles, position, ETA, the forecast
  hour, weather values, per-variable levels, `drivers`, `driver_text`, `unknown_reason`);
  then `recommendation` (`state` `RECOMMENDED | LEAST_RISK | WITHHELD`, `route_id`, which is
  `null` when withheld, `ranking`, `low_confidence`, the deciding key per other route),
  `explanation`, `partial_data` (UNKNOWN checkpoints and miles over all routes) and the
  Open-Meteo attribution.
- **Shown numbers.** Every number is already at display precision and is the one the
  explanation quotes: miles 0.1 (a nonzero amount never shows as 0), average risk 0.01,
  `coverage` the complement of the UNKNOWN percentage at 0.1% (so 0.965 beside "3.5% of
  miles without forecast"). Wind and gusts are shown at 0.1 mph and rain and snow at 0.01
  in/hr, half up, except that a shown value never falls in another band than its level:
  54.96 mph is Severe and shows as 54.9, not 55.0, and 1.004 in/hr of rain (No Travel,
  strictly above 1.00) shows as 1.01. Instants are in the trip's zone, to the second.
- **Driver text (FR-10).** Built from the same values: "Wind 47 mph with 42,000 lb load →
  No Travel (load rule)", "Wind 40 mph and snow 2.5 in/hr → Severe"; an UNKNOWN
  checkpoint says "Forecast unavailable" or "Beyond forecast range". `drivers[].load_rule`
  says the load set that variable's level; "(load rule)" in the text means it also set
  the checkpoint's level.
- **Weather failures (FR-11, NFR-R3).** A failed or refused Open-Meteo chunk, missing values
  or an ETA past the forecast make UNKNOWN checkpoints and the answer is still `200`; with
  no forecast anywhere the recommendation is withheld. Only the 25 s search deadline is an
  error (`504 search_deadline_exceeded`).
- **Latency** (in-process against live TomTom and Open-Meteo, Dallas → Denver at 25 mi,
  weather cache emptied before each of 5 runs with fresh departures, 2026-12-06): cold
  `/assessments` p50 1.17 s (max 1.79 s, NFR-P5/P4 target 1.5 s), load change p50 0.03 s
  (target 1 s), interval change 25 → 10 mi p50 1.13 s (target 3 s cold). With `/routes`
  answering in its 2.7 s budget (p50 2.76 s), the scored result is ready about 4.0 s after
  the search starts (p50), inside NFR-P4's 6 s, which `/heatmap` (STORY-10) shares by
  running alongside `/assessments`. A search that needs the 4.5 s grace wait for a
  second route and then a slow cold weather fetch (1.8 s) is close to 6.3 s plus the
  network: the p50 holds, the tail depends on TomTom. A `perf` test holds a warm reference
  request under 300 ms (it takes about 25 ms). `/assessments` sends `Server-Timing:
  app;dur=<ms>`, and `backend/scripts/measure_assessments.py` repeats the measurement,
  in-process with `TOMTOM_API_KEY` set or with `--base-url` against a deployment.

### Frontend API fixtures

`frontend/src/test/fixtures/api/<name>.json` hold the real `/routes`, `/assessments` and
`/heatmap` answers for `reference` (Dallas → Denver: Moderate, High and Severe, a load-rule
escalation and one UNKNOWN), `all_no_travel`, `partial` (3 UNKNOWN of 26 checkpoints),
`withheld`, `fewer_routes`, `fewer_routes_in_time` (the alternatives call fails and a
via-point finds route B), `low_confidence` (the winner has 17.9% UNKNOWN) and
`long_trip` (Seattle → Miami, over 48 h of driving; its heatmap is the partial case:
2.0° lattice, 38 of 109 nodes UNKNOWN, `coverage.partial` true, `retry_after_s` 60). The
reference heatmap has one node at 47.2 mph off every route (No Travel with the 42,000 lb
load), one node without data and one whose snow passes over the slider's hours. A
management command runs the three views over hand-built TomTom routes and edited recorded
Open-Meteo forecasts (`backend/tests/api/scenarios.py`), with the clock and the quota's
minute window frozen. It sends `/assessments` and then `/heatmap` once each, as their
first answers: the long trip's 349 checkpoints leave its heatmap 71 calls of the minute,
so the fixture holds that partial first answer, not the refreshed one:

```bash
cd backend
DJANGO_SETTINGS_MODULE=tests.settings uv run python manage.py export_api_fixtures          # write
DJANGO_SETTINGS_MODULE=tests.settings uv run python manage.py export_api_fixtures --check  # compare
```

The same command writes `places/<query>.json` (the `/places` answers for `dall`, `dallas`,
`denver` and `chicago`, from the recorded Geoapify responses through the real view) and
`frontend/src/api/limits.json`, the input limits the API validates against (load bounds,
intervals and default, departure window, same-place distance, query length). The trip form
reads its limits from that file, so no bound is typed twice (rule.md §7).

CI runs `--check`: a backend change that changes a response or a limit fails until the files
are regenerated and committed. The files are generated, so Prettier skips them.

## Heatmap (`POST /api/v1/heatmap`)

`backend/truckwx/services/heatmap.py` returns the forecast risk around the shown routes for
the 49 slider positions, so the browser renders and scrubs the heatmap with no further
request (FR-19, FR-20, ARCHITECTURE §3.5 and §4).

- **Request.** The `/assessments` body, `{"routes", "departure_at", "timezone", "load_lb",
  "interval_mi", "scenario"}`, validated the same way. The corridor uses the routes'
  coordinates; `interval_mi` only tells the heatmap how many checkpoint calls the same
  search needs, so it can leave them free (see "Quota").
- **Corridor.** The union of 30 mi buffers around every route (`CORRIDOR_HALF_WIDTH_MI`,
  A-11), drawn in an equal-area projection (EPSG:5070, `pyproj` and `shapely`), so a mile
  is the same everywhere in the lower 48. The response sends it as a GeoJSON
  `MultiPolygon` in lon/lat, simplified to 0.5 mi; the frontend clips the field to it.
- **Lattice.** A global 0.5° grid with its origin at 24°N, 125°W (ADR-07): node `(i, j)` is
  at `(24 + 0.5 i, −125 + 0.5 j)`. A node is in the heatmap when its cell (the 0.5° square
  centred on it) touches the corridor, so every node lies within 30 mi plus half a cell
  diagonal of a route. Every search uses the same nodes, so their cached forecasts serve
  any trip through the area for 30 minutes. A 1,000 mi trip has about 240 nodes (Denver →
  Chicago over three routes: 236). A step serves at most `HEATMAP_MAX_NODES` = 400 nodes;
  the coarser steps are 1.0° and 2.0° (every other node of the step before, so the cache
  keys are still shared), chosen by node count and by the quota (see "Quota").
  `lattice.step_deg` says which step was served.
- **Hours.** `hours[k]` for `k` = 0…48 is the forecast hour that contains departure + `k` h
  (A-06), in the trip's zone: departing 08:15 CT, `hours[6].slot_start` is 14:00 CT. Each
  node is classified for each hour by the same domain classifier as the checkpoints, with
  the user's load, into four layers: `overall` (the checkpoint rule: max of the three, with
  the partial-data rule) and `wind`, `rain`, `snow` (the level that variable alone gives,
  wind after the load rules). The frontend never classifies.
- **Encoding.** Little-endian typed arrays, base64 in JSON:
  - `nodes`: Uint16 per node, its local cell index `(i − i_min) × cols + (j − j_min)`,
    ascending;
  - `levels`: Uint8 `[layer 4][hour 49][node N]`, layers `overall, wind, rain, snow`;
    0–4 = `LOW` … `NO_TRAVEL`, 5 = UNKNOWN;
  - `values`: Int16 `[variable 4][hour 49][node N]`, variables `wind, gust` (×10 mph),
    `rain` (×1000 in/hr), `snow` (×100 in/hr); −32768 = missing. They are the numbers a
    checkpoint card shows for the same forecast (each inside its own level's band,
    missing beside an UNKNOWN level; gusts have no level and show whenever valid), so a
    47.2 mph node decodes to 472.
  - `coverage`: `nodes`; `unknown_nodes`, the nodes with an UNKNOWN overall level in at
    least one hour; `partial`, true when some nodes are UNKNOWN only because the quota had
    no room for them; and `retry_after_s`, the seconds after which one refresh can fill
    them (`null` when not partial).
  The reference fixture's heatmap is 131 KB raw. With distinct weather at every node and
  hour (the least compressible case) the reference corridor stays under 150 KB gzip and a
  400-node corridor under NFR-P8's 500 KB; tests check both. The reference fixture's
  `PASSING_SNOW` node turns High from departure + 6 h to + 17 h, so scrubbing changes it.
- **Missing weather (NFR-R3).** A failed chunk, a node without data or an hour past the
  forecast is UNKNOWN (level 5, values missing) in every layer, never Low; the answer is
  still `200`.
- **Quota (FR-24, ADR-07).** The heatmap never waits for the minute and never takes the
  same search's checkpoint calls:
  - Its room is `min(the heatmap's 70% share left in each window, the checkpoints' 90% left
    − this search's checkpoint calls)`. The checkpoint calls are those of the request's
    routes at its `interval_mi`, minus points already cached or being fetched. Each heatmap
    chunk counts them again when it is reserved, under the quota lock that every
    reservation takes, so calls another request reserved a moment ago count once, as
    spent. Whichever of `/assessments` and `/heatmap` reserves first, even when both run
    at once as the browser sends them, the checkpoints still fit: the recommendation
    always goes first.
  - It serves the finest of 0.5°, 1.0° and 2.0° whose node count fits the cap and whose
    uncached nodes fit the room, read after that step's geometry. Nodes go out nearest
    the routes first and a heatmap chunk is cut to the calls left when it is reserved, so
    when the minute is short, by planning or by a reservation made meanwhile, the nodes
    left UNKNOWN are the farthest; the answer is `200` with `coverage.partial` and
    `retry_after_s` (the minute's rollover).
  - `503 upstream_quota_exhausted` with `retry_after_s` and `Retry-After` remains only when
    the hour or day window cannot hold the chosen step (whatever the minute's room), when
    the minute has no room for a single node and no node is cached or being fetched, or
    when every node is refused (another search took the room, or an Open-Meteo 429). A
    repeat in a spent minute, such as a load change, serves its cached nodes as a partial.
    Every `retry_after_s`, partial or 503, is capped at an hour (`RETRY_AFTER_CAP_S`).
  - A point another request is already fetching is waited for, not fetched again (one
    process serves every request, ADR-09): two cold heatmaps at once fetch each node once.
  - Fixtures (frozen minute, `/assessments` first): Dallas → Denver is whole at 0.5°;
    Seattle → Miami (349 checkpoints at 25 mi, then 109 nodes at 2.0°) leaves the heatmap
    71 calls, so its fixture is the partial case: 71 nodes, 38 UNKNOWN, `retry_after_s` 60.
  - Carry-over for STORY-14: the 503's `message` is the generic "Too many searches. Try
    again in N s."; for `/heatmap` the frontend shows its own heatmap quota text (FR-24)
    instead, and labels a partial or coarser heatmap from `coverage` and
    `lattice.step_deg`.
- **Cold-search budget (NFR-R5).** A cold 1,000 mi search costs about 124 checkpoint calls
  plus about 240 node calls, so the free tier's 10,000 calls a day allow about 25 fully
  cold reference searches; a warm or overlapping search costs nothing, and
  `OPEN_METEO_API_KEY` lifts the caps.
- **Latency (NFR-P4).** In-process against live TomTom and Open-Meteo, cache emptied
  before each run, `/assessments` and `/heatmap` sent at once with the same body as the
  browser sends them (`backend/scripts/measure_assessments.py`, 2026-12-07, 3 runs):
  Dallas → Denver at 25 mi, cold: `/routes` p50 2.77 s, `/heatmap` p50 1.36 s (max 1.86 s)
  at 0.5° (171 nodes, whole), so the heatmap is ready 4.13 s after the search starts and
  the full result 4.17 s (p50, target 6 s); a load change re-runs both in 0.47 s (p50,
  NFR-P4 warm target 1.5 s). A `perf` test repeats the cold pair against Open-Meteo
  answering in its recorded 0.9 s per call and requires it under 6 − 2.74 s (it takes about
  1.6 s); another keeps classifying and encoding 260 nodes × 49 hours × 4 layers of
  distinct weather under 300 ms. `/heatmap` sends `Server-Timing`.

## Heatmap layer (frontend)

`frontend/src/map/` draws the `/heatmap` response as one MapLibre custom WebGL2 layer
(ARCHITECTURE §4.4, ADR-06). Scrubbing the hour changes one uniform; nothing is fetched,
decoded, uploaded or re-created.

- **Worker decode.** `heatmap.worker.ts` decodes the base64 arrays, packs the levels into a
  `rows × cols × 49` `RGBA8UI` texture array (R overall, G wind, B rain, A snow; 255 = no
  node), triangulates the corridor `MultiPolygon` with its holes (earcut, Web Mercator) and
  transfers the buffers back. The main thread only uploads them, once per response.
- **Shader.** The fragment shader finds the 4 lattice nodes around each pixel. Each node's
  cell shows its own level's exact colour at its core, as the checkpoints and the hover do
  (FR-19); a band of ±0.33 cells around the midline between two nodes
  (`tokens.mapLayer.heatBlendHalfWidth`) blends their colours. A node's weight falls with
  smoothstep over a rounded distance (the cube root of |dx|³ + |dy|³), so a lone node
  reads as a soft rounded patch rather than a block at zoom 5–8 and the field never shows
  an in-between class. The centre half of each cell stays within ΔE 5 of its node's colour
  (an e2e test). Nodes outside the corridor are left out; UNKNOWN nodes (level 5) draw a
  diagonal hatch in the `unknown` token, never the Low colour, at full strength up to that
  band. No Travel nodes (level 4) carry sparse round dots, their colour moved 30% toward
  the surface token every 10 px, so the worst level does not rest on hue alone; the dots
  show only where the No Travel node holds at least half the blend weight, so they never
  mark a neighbour's cell. Any lattice step (0.5°, 1.0°, 2.0°) renders the same way: the
  step is a uniform.
- **Corridor edge.** The worker adds a fringe along every corridor ring edge, which the
  vertex shader pushes one device pixel out and the fragment shader fades by coverage, so
  the edge is smooth without MSAA. MSAA was measured and left off: on the reference
  laptop's Intel iGPU it raised the uncapped median frame from 4.6 to 6.8 ms and the p99
  from 19.2 to 32.5 ms, for every basemap line as well as the field.
- **Palette and opacity.** The palette is a 6 × 1 texture built from `tokens.risk`; its
  alpha is each level's field opacity (`tokens.mapLayer.heatOpacity`: Low 0.28, Moderate
  0.45, High 0.60, Severe 0.74, No Travel 0.88, UNKNOWN 0.62). The risk colours are dark
  enough for lines and badges, so on the field the opacity carries the order: Low is a
  tint (1.40:1 on the land), contrast with the land rises 2.13, 4.10, 7.36 and 13.68 to No
  Travel, and neighbouring levels stay at least 0.10 OKLab apart (the closest pair is 0.123;
  `tokens.a11y.test.ts` holds Low ≤ 1.6:1, a strict rise and ≥ 0.10). The route keeps at least 4.36:1 against
  every level on positron's land, water and parks: its dark line carries it over Low and
  Moderate, its white casing over High, Severe and No Travel. STORY-15's route layer must
  keep that casing: over Severe and No Travel the line alone is 2.2:1 and 1.2:1.
- **Hour change.** `setHour` cross-fades from the previous hour in 150 ms (`uMix`) on
  `tokens.easing.standard`. An hour that arrives within a fade of the last one (a slider
  drag, a held key) switches at once, so the field tracks the thumb; a single step and Play
  fade. Reduced motion is always instant. `setVariable`, `setVisible` and `setOpacity` are
  uniform changes too.
- **Order.** The field sits above every basemap fill and road and below the basemap's
  place labels (`firstSymbolLayer`), so town names stay readable; route lines go above it
  and below the labels too (STORY-15).
- **MapLibre** (pinned) and its worker load lazily on first map use, so they stay out of
  the initial bundle. `basemap.ts` turns positron's solid "dashed" lines (`[2, 0]`) into
  plain lines: MapLibre otherwise compiles its dash shader on the first frame at zoom 6, a
  60–75 ms main-thread task. Positron's truly dashed lines (county boundaries from zoom 8,
  rail from 13) need that shader on the first zoom-in, so `MapController.create` draws one
  transparent dashed line after load and resolves after that frame: the 55–80 ms link
  happens behind the loading state instead of mid-zoom. The shell's `MapController.open`
  drops the solid patterns from the style JSON before it loads, and draws the warm-up line
  once its map has been still for 5 s after the loading cover fades: done during start-up,
  both cost CI's software-WebGL Lighthouse run about 90 ms of blocking time.
- **Hover.** `sampleHeatmap()` (pure TS, `lattice.ts`) returns the nearest node's level and
  raw values for an hour and layer, or `null` off the corridor.

### Dev harness (`/__dev/heatmap/`)

A separate Vite entry that `npm run build` leaves out. It shows a fixture's heatmap with a
plain hour slider labelled as FR-20 has it ("Tue 2 PM CT · +6 h after departure", in the
trip's time zone), Play (2 h/s), a variable select, a visibility toggle and a hover
readout ("Snow: Low · wind 4.1 mph, gusts 6.0 mph · rain 0.00 in/h · snow 0.00 in/h").
`?fixture=<name>` picks one of `src/test/fixtures/api/*.json`, or `moving`: the reference
fixture with a storm band moving east 0.2° an hour from 106°W (No Travel wind over Raton
at +7 h, over Oklahoma City at +42 h), made in the page so the slider and the cross-fade
have weather to show. The panel comes before the map in the tab order. `/__dev/heatmap`
without the slash redirects there (dev server and harness preview). If the basemap style
does not load (an HTTP error, offline), the page says so and offers Retry. On a map 640 px
wide or less MapLibre's credit is compact: it shows on load and folds to its (i) button
on the first press, wheel or key on the map (a fold on a timer counted as layout shift), in
the tokens' muted text, links included (`src/map/mapChrome.css`). Where the panel sits under the map, the camera fit keeps the
corridor clear of that credit.

```bash
cd frontend
npm run dev                   # http://localhost:5173/__dev/heatmap/
npm run build:harness         # dist-harness/, served by `npm run preview -- --mode harness`
```

The Playwright specs in `e2e/heatmap.spec.ts` run against it: corridor clipping, layer
order, the hatch over UNKNOWN nodes (screenshot pixel readback), the centre half of each
level's cell within ΔE 5 of that level, the blend band between a No Travel and a Low node
(a mix of their colours, never an averaged level), no No Travel dots in the cells next to
a No Travel node, the 2.0° step, no request or layer change while scrubbing, each
variable's own layer at the snow node at +6 h, the hover hint while loading and while the
heatmap is hidden, the moving storm, the camera fit at 768 × 1024, the fit above the
credit on a phone, its muted text and its fold on input, no layout shift as the credit loads, the long trip's field
beside its thinner route lines on a phone, the tab order, the canvas focus ring and the
checkbox's 44 px target, the tighter panel below 480 px that keeps every 44 px target, a
basemap style that answers 500 or is unreachable (the alert, then Retry), one panel height
in every state and with the longest summary at 360, 768 and 1280 px, in the page font and
in a wide one, one toast and alert width, the loading bar, the path without its slash, and
reduced motion. Headless Chrome renders with SwiftShader there, and the specs ignore only
its "GPU stall due to ReadPixels" driver notice.

### `npm run perf:slider`

```bash
cd frontend
npm run perf:slider                         # builds the harness, then measures
npm run perf:slider -- --no-build           # reuse dist-harness/
npm run perf:slider -- --blank-basemap      # heatmap only, no basemap tiles
npm run perf:slider -- --uncapped           # no vsync or frame-rate limit: frame cost
PERF_CHANNEL=msedge npm run perf:slider     # another installed browser (default: chrome)
```

It serves the harness, opens it in headed Chrome at 1440 × 900 and records every
main-thread task over 50 ms (`PerformanceObserver`) and the frame gaps while it:

1. drags the hour 0 → 48 → 0, plays at 2 h/s for 6 s, then pans and zooms; then does it
   all again from the same camera with the heatmap hidden. That control (`BASE` in the
   output, `control` in the summary) shows the long tasks the map has without the layer,
   for example from a busy GPU; it is printed beside phase 1 and does not gate;
2. loads a synthetic 450-node heatmap shaped like a corridor, a band that wanders over 30
   lattice columns with a 242-point outline (worker decode and triangulation, upload,
   first frame);
3. drags the hour 0 → 48 → 0 over that heatmap;
4. in 9 fresh browsers (no shader, tile or glyph left from a run before), zooms in from the
   first load past zoom 8, each run followed by one with the heatmap hidden. Each run lists
   the shader programs MapLibre links during the zoom and splits every long task into
   MapLibre's render phases, then names it from a Chrome trace recorded without the CPU
   sampler (`perf-results/cold-zoom-trace-<run>-<on|hidden>.json`), with the main thread's
   CPU time in the task and the time it spent waiting.

It writes a Chrome trace (`perf-results/slider-trace.json`, open it in DevTools →
Performance) and `perf-results/summary.json`, and exits 1 on any long task in phases 1–3,
on any shader program linked during a cold zoom, or on a cold zoom with the heatmap whose
long task kept the main thread busy for 50 ms (CPU time, not wall time). A cold zoom's
other long tasks are the main thread waiting: in compositor `Commit` while the compositor
waits on the GPU process. Other processes' load on the GPU stretches that wait, so its
count depends on the machine. It is printed by wall clock beside the heatmap-hidden pairs
and the machine's CPU and GPU 3D load (Windows counters, before and after the run), and
does not gate. `--uncapped` measures what a frame costs rather than the display's cadence;
it saturates the main thread, so its long-task counts are not the gate.
Results on the reference laptop (Intel iGPU, Chrome 158, 2026-12-07), where other work
keeps about 55% of the CPU busy: every phase runs at a median 56–57 fps (p95 frame gap
17.9–18.8 ms), the rate an idle page gets on this display. In 4 runs, phases 2 and 3 had
no long task. Phase 1 had none in 2 runs, one 74 ms task with 3 ms of script in it in
another, and six 59–116 ms tasks in the fourth; the previous build, run in between under
the same load, had 0, 0 and 2. Before the dashed-line warm-up, 3 of 4 cold first zooms
had a 66–89 ms task, 54–76 ms of it MapLibre linking its dash shader. With it, 3 of 36
cold zooms had one, no program was linked in any, and each (78–96 ms) was Chrome's
compositor `Commit`, not script. In 2 runs after QA round 1 (same laptop and day, a lighter
load, the display at 60 Hz): phases 1–3 and the heatmap-hidden control had no long task
and a median 60 fps. The p95 frame gap was 16.8–17.0 ms, except in one run's 36-frame
450-node load (50 ms, a few dropped frames but no task over 50 ms). 1 of 18 cold zooms had
two tasks (81 and 51 ms), again compositor `Commit` with no program linked. Their trace
gives the main thread 5.2 and 4.4 ms of CPU in them. It was waiting in `Commit` (77 and
48 ms, 0.3 ms of CPU each) while the compositor thread waited on the GPU process.
In 2 runs after design round 2 (same laptop and day; other processes held 30–41% of the
GPU's 3D engine and 15–27% of the CPU), no cold zoom had a long task: 0 of 18 with the
heatmap and 0 of 18 with it hidden, with no program linked. Phases 1 and 2 and the control
had none. Phase 3 had none in one run. In the other it had one 66 ms task with 6.3 ms of
main-thread CPU, inside a MapLibre animation frame. Over the same 66 ms a worker thread
in the same renderer got 7.8 ms of CPU in a 289 ms garbage collection, so the renderer
was descheduled. That run exits 1, as the gate says it must. Each trace's other long task
(222 and 313 ms, nearly all CPU) is V8 starting the trace's CPU sampler, before phase 1
starts measuring.

## Frontend shell

**Design tokens.** `frontend/src/design/tokens.ts` is the only place a colour, size, shadow,
z-index, duration or easing is written (rule.md §9). A small Vite plugin turns it into
`virtual:tokens.css` (`tokens.risk.noTravel` → `--risk-no-travel`) for the CSS Modules, and
map code imports the module directly. Under `prefers-reduced-motion: reduce` the plugin sets
every `--duration-*` to `0s`, so every transition built from the tokens switches off with it.

- **Neutrals** are low-saturation cool greys, so risk is the only saturated colour on screen.
- **Risk scale** (Low → No Travel, then UNKNOWN): `#b46d0f`, `#973e16`, `#740604`, `#4a002a`,
  `#010055`, and a neutral `#71777d`. The hue runs amber → red → wine → navy. OKLCH lightness
  drops at least 12 points Low → Moderate → High, then at least 6 for each of the last two
  steps, so the order survives greyscale; chroma stays at or above 0.12 (0.11 for Severe and
  No Travel), so no level reads as black. `tokens.a11y.test.ts` checks that every risk colour
  is at least 3:1 on the panel, the basemap land and water, and the road casing; that
  neighbouring levels stay more than ΔE 10 apart (OKLab) for normal, protan, deutan and
  tritan vision (Viénot/Brettel simulation); that UNKNOWN is neutral and never close to a
  level; and that text is at least 4.5:1 and focus ring and control outlines at least 3:1.
  The 3:1 floor on water is why Low is a deep amber rather than a yellow. Chroma 0.12 on all
  five levels is out of reach: inside sRGB, no such palette also keeps Severe and No Travel
  apart for protan vision.
- **Field errors** use `danger` (`#b42318`), a plain red kept apart from the risk scale's
  crimson and plum, at least 4.5:1 on every panel background.
- **Type:** Inter (variable, Latin subset, self-hosted from `@fontsource-variable/inter`)
  with tabular numerals on figures (the `.num` class); four sizes (12, 14, 16, 20 px).
- **Basemap:** OpenFreeMap Positron with its paints replaced from `tokens.map` on load
  (`src/map/basemap.ts`). If the style fails, or does not answer within 10 s
  (`STYLE_TIMEOUT_MS`), the map switches to a plain land-coloured style and shows "Basemap
  unavailable" (risk R4); a late answer is dropped. Retry asks for the style again: the
  button reads "Retrying…" for at least 600 ms, and the banner then either goes ("Basemap
  restored.") or says it is still unavailable. Its lines and labels are revealed one frame
  apart once it has drawn (`src/map/basemapStages.ts`, see "Lighthouse and the GPU"), and
  the loading cover fades on the next `idle`, 1.5 s after the reveal at the latest. A tile
  that never arrives holds MapLibre's `load` back for good, so the reveal starts 10 s
  after the style at the latest.

**Responsive layout** (`src/app/AppShell.tsx`). The layout is picked in JS from the token
breakpoints and set as `data-layout`, so the CSS has no pixel media queries.

| Width | Layout |
|---|---|
| ≥ 1280 px | Side panel (400 px), map beside it, forecast timeline under the map |
| 768–1279 px | Floating panel over the map that hugs its content; a tab collapses it. Until the user pans or zooms, the camera refits the US to the area the panel leaves free; after that it only shifts the padding, so the user's view stays |
| < 768 px | Map on top, timeline pinned above a bottom sheet; the sheet snaps between a peek and expanded with CSS scroll-snap, and its header is a button that toggles it |

DOM order is the tab order: skip link → panel → map → timeline. The panel holds the
`banner`, `main` and `contentinfo` landmarks; the map and timeline are labelled regions.
One `LiveRegion` (polite and assertive) announces changes. Without WebGL2 the map never runs
and the map area explains why (S11); its files may already be prefetched (see "Trip form",
Performance), since checking for WebGL2 is a long task left to when the map starts. A failed
map download shows a retry.

**Map chunk.** The map area is loaded with `React.lazy`, and MapLibre is fetched beside it
(`loadMapLibre`), so both stay out of the 250 KB initial budget (78.0 KB gzip). One
`MapController` (`src/map/MapController.ts`, from STORY-11) owns the map: `open` builds the
shell's map (muted basemap, loading cover, fallback, panel inset), `create` the dev
harness's. The shell credits the basemap in the panel footnote, so its map has no
attribution control; the heatmap layer and its worker start with the first heatmap.

## Trip form

`frontend/src/trip/` (STORY-13). The panel shows the S1 statement and example chip, then the
form; its state is one zustand store (`useTripForm`), and the search itself is STORY-14.

- **Places.** Two React Aria comboboxes over `GET /api/v1/places`. `usePlaces` waits 250 ms
  after the last keystroke, starts at 3 characters, shows at most 5 suggestions and parses
  every answer with Zod (`zod/mini`), a place's time zone included: one the browser cannot
  format is rejected like any malformed answer. A field is resolved only when a suggestion is
  chosen (↑/↓, Enter, Esc; ↓ on a shut list opens it on the first option); changing a
  character un-resolves it. The list opens only on suggestions or "No US
  places match."; before that, a hint under the field says "Type 3 or more letters." or, while
  the first search for a text runs, "Searching…" (an open list stays open and says it there).
  Below 3 characters no old suggestions show, and a search the text has moved past is
  aborted. While a search runs, the last answer stays only if the new text extends the old
  one ("dall" → "dalla"); a replaced text ("denver" → "austin") shows "Searching…", with no
  old option to see or pick. If place search fails, "Place search is unavailable. Try again." appears
  under the field with a Retry, and the typed text stays; a retry that answers opens the
  list, even when nothing matched. Places under 1 mi apart (haversine with the
  backend's radius) are "the same place". Swap exchanges the two fields.
- **Departure and time zones.** The date and time are a wall clock read in the **origin's
  IANA zone** (from `/places`), or the browser's zone before an origin is chosen. Editing a
  chosen origin keeps its zone; only emptying the field drops it. The field shows the
  abbreviation in force on that date (CST or CDT), then the day and the zone's name
  ("Today · Central Time, the origin's time zone."), the day kept whole on its line.
  - Until the user sets the date or time, the departure is the default: now rounded up to
    the next 15 minutes **in the trip's zone**. It is recomputed on every zone change
    (choosing, swapping, emptying the origin, the example chip) and rolls forward with the
    clock, so the example trip is valid from any browser zone.
  - Once the user has set it, a zone change keeps the wall clock (08:00 stays 08:00) and says
    so in one line ("Time zone changed to Central Time. Departure kept at 8:00 AM."); the
    next date or time edit clears the note, and "Now" returns to the default.
  - The window is now − 15 min to now + 48 h. Its error names quarter hours inside it
    ("Departure must be between Dec 8, 7:45 AM and Dec 10, 7:45 AM CST (up to 48 h
    ahead).") and is announced once, not each time the clock moves the times.
  - `@internationalized/date` resolves the wall clock: a time in the spring-forward gap is
    rejected ("This time does not exist in Central Time on that date."), and a fall-back
    time takes its first occurrence (01:30 on 2026-11-01 in Chicago is `-05:00`). The API
    gets one ISO 8601 instant with the offset, e.g. `2026-12-08T08:00:00-07:00` for 08:00
    in Denver.
- **Load and interval.** "Load weight (cargo)" takes whole pounds with or without commas,
  0–80,000, and opens the numeric keyboard on phones. The 10 / 25 / 50 mi interval is a radio
  group (arrow keys), 25 by default.
- **Errors and submit.** Each error sits under its field, is linked with `aria-describedby`
  and is spoken through the `LiveRegion`. "Find routes" stays focusable while the trip is
  incomplete (`aria-disabled`) with the reason under it, in field order ("Choose an origin
  from the list."); it stays in view at the bottom of the panel, and never covers the focused
  control: the panel's scrollers keep `scroll-padding` for it, and a control focused under
  it is scrolled clear (WCAG 2.4.11). Enter in any field submits a valid form. A blocked
  submit is spoken assertively, marks every unfinished field (an unchosen place too) and
  moves focus to the first, at the part at fault for the departure (its first empty segment,
  or the time for a time that does not exist). An empty load shows its error only after a
  submit is tried. Swap, Now and Retry are small chips with a full 44 px hit area over empty
  space, never over a field.
- **Performance.** The form selects only its error messages from the store and each field is
  memoised, so a keystroke re-renders only its own field, never the map (render-count tests
  guard both). The form is a lazy chunk (React Aria, the date library, `zod/mini` and place
  search, 84.7 KB gzip; React Aria's strings are kept for en-US only by
  `@react-aria/optimize-locales-plugin`), with a Retry if the download fails; the initial
  bundle is 93.7 KB gzip of the 250 KB budget. `limits.json` is a typed import checked by a
  unit test, so Zod stays out of it.
  - Typing: the suggestions handed to the combobox are memoised, the departure is resolved
    once per date, time, zone and minute (not per keystroke in another field), and while a
    first search runs the list stays shut (a "Searching…" hint instead), so no popover mounts
    and positions itself per key. Gates (production build, 1280×800, Event Timing, median of
    3 interleaved runs): key handling p95 ≤ 16 ms at 1× and keydown-to-next-paint p75
    ≤ 200 ms at 4× CPU; measured 12 ms and 64 ms.
  - What is left per key is React Aria's, by CPU profile: `useComboBox` and
    `useComboBoxState` (collection rebuild and filter), `useSelectableCollection`,
    `useOverlayPosition`'s `updatePosition` while the list is open, and `mergeProps`. Our
    components take under 2 % of it. A lighter combobox would be the next step.
  - First load: the chunk is requested as `TripPanel` is evaluated, with the entry, and the
    panel shows a static skeleton of the form's exact size (no shimmer, CLS 0.0003). First
    paint to a usable form, cold, median of 3 interleaved runs at 1280 and 360 px: 425–450 ms
    at 1× and 1.83–2.0 s at 4× CPU on Fast 4G (gates 500 ms and 2.0 s; single 4× runs spread
    1.6–2.2 s). Mounting the form is most of it (React Aria, `@internationalized/date` and
    react-dom). A `modulepreload` for the chunk was measured and dropped: it starts the
    download earlier, but the form commits no sooner.
  - The map starts in the task after the form commits, with its WebGL2 check (a context
    creation, up to about 0.2 s). Meanwhile the network is free: once the form's chunk has
    arrived, `warmMap` (`src/app/warmMap.ts`) prefetches MapLibre and the map chunks (links the
    build puts in a `<template>`, `scripts/prefetch-map.ts`), and the basemap style, TileJSON,
    sprites, the labels' Latin glyphs and the first view's tiles (the US fit computed as
    MapLibre does it, checked against its requests at 360, 1280 and 1920 px; left to the map
    on a tablet, where the panel sets the view). Map shown, branch minus main, fresh browser
    profile: −200 to −320 ms at 1× and +450 to +460 ms at 4× on Fast 4G (gates +300 ms and
    +1.0 s; it was +0.67 s and +2.97 s). With the HTTP cache disabled, which no visitor has,
    nothing prefetched is reused and 4× stays at +1.5 to +1.9 s.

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
- **Lighthouse Performance in CI is a guard at 0.80, not the 0.90 target:** the runner has
  no GPU, so it measures software WebGL (see "Lighthouse and the GPU"). Stripping visible
  basemap content to pass was rejected; the 0.90 check runs on a machine with a GPU. Only
  work that never reaches the screen at S1 was cut: `boundary_disputed` starts at zoom 5,
  since S1 renders byte-identical without it, and it still draws when zoomed in.
- **Health `version`:** the backend package version (`truckwx.__version__`), so no extra
  environment variable is needed.
- **Heatmap as a custom WebGL2 layer** (ADR-06): one texture upload per response and one
  uniform per hour keep scrubbing free of main-thread work. deck.gl was rejected for its
  bundle size and per-tick layer descriptors, MapLibre's `heatmap` layer for its density
  semantics (it sums points; risk levels must not add up), and GeoJSON cells because every
  tick would re-layout them.
- **Top-level `docs/`** (rule.md §4): `docs/screenshots/` holds the README's annotated
  images and, in `tools/`, the scripts that capture and annotate them from the running app,
  so they can be regenerated after a UI change instead of edited by hand.
