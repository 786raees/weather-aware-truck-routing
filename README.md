# Weather-Aware Truck Routing

Plan a US truck trip, compare up to three routes and see the forecast weather risk at the
truck's ETA along each one. A Django REST API does the routing, weather and risk work; a
React SPA shows the routes, checkpoints and a 0–48 h corridor heatmap. Both ship as one
service.

Status: scaffolding (STORY-01). The live URL, architecture summary, external APIs and risk
rules are added by the stories that build them. Design details: [ARCHITECTURE.md](ARCHITECTURE.md);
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
| `DJANGO_ALLOWED_HOSTS` | backend | No (default `localhost,127.0.0.1`) | `<app>.up.railway.app` | Comma-separated host names Django answers |
| `CSRF_TRUSTED_ORIGINS` | backend | No | `https://<app>.up.railway.app` | Comma-separated trusted origins for unsafe methods |
| `CORS_ALLOWED_ORIGINS` | backend | No | *(empty)* | Comma-separated origins; empty when the SPA is same-origin |
| `TOMTOM_API_KEY` | backend | For routing | `your-tomtom-key` | TomTom Routing API key (secret) |
| `GEOAPIFY_API_KEY` | backend | For place search | `your-geoapify-key` | Geoapify Autocomplete key (secret) |
| `OPEN_METEO_API_KEY` | backend | No | *(empty)* | Paid Open-Meteo key; empty uses the free endpoint |
| `TOMTOM_BASE_URL` | backend | No | `https://api.tomtom.com` | TomTom API base URL |
| `GEOAPIFY_BASE_URL` | backend | No | `https://api.geoapify.com` | Geoapify API base URL |
| `OPEN_METEO_BASE_URL` | backend | No | `https://api.open-meteo.com` | Open-Meteo API base URL |
| `LOG_LEVEL` | backend | No (default `INFO`) | `INFO` | Root log level |
| `PORT` | container | No (default `8000`; Railway sets it) | `8000` | Port gunicorn binds to in the Docker image; `runserver` ignores it |
| `VITE_API_BASE_URL` | frontend | No | `/api/v1` | API base URL; same-origin by default |
| `VITE_MAP_STYLE_URL` | frontend | No | `https://tiles.openfreemap.org/styles/positron` | Basemap style URL (public, no key) |

`PORT` is not in `backend/.env.example`: only the Dockerfile's gunicorn command reads it, and
the hosting platform sets it.

## Running the checks

Run all of these before every commit (rule.md §12); CI runs the same set.

```bash
cd backend
uv run ruff format --check .
uv run ruff check .
uv run mypy truckwx/domain
uv run pytest --cov           # 100% branch coverage enforced on truckwx/domain

cd frontend
npm run typecheck
npm run lint
npm run format:check
npm test
npm run build && npm run check:bundle   # initial JS + CSS <= 250 KB gzip
npm run e2e                   # Playwright smoke test (run `npx playwright install chromium` once)
```

## Decisions

- **Repository layout** (rule.md §4): `backend/` (Django + DRF API), `frontend/` (React +
  TypeScript + Vite SPA, with build and check scripts in `frontend/scripts/`), `.githooks/`
  (tracked `commit-msg` hook), `.github/` (CI workflow), `stories/` (implementation stories),
  `rule.md`, `PRD.md`, `ARCHITECTURE.md` and this README.
- **Root `Dockerfile` and `.dockerignore`:** one image builds the SPA and runs Django, so the
  API and the SPA share one origin and one Railway service (ARCHITECTURE §7.1).
- **SPA served from WhiteNoise's root:** the built `frontend/dist` is served at `/` with
  `WHITENOISE_ROOT` and precompressed with `python -m whitenoise.compress` at image build,
  instead of `collectstatic` (the app has no Django static files). Hashed `assets/*` files
  are cached as immutable; `index.html` is returned with `no-cache` for every non-API path.
- **No database:** the API is stateless, so `DATABASES` is empty and no auth or session apps
  are installed.
- **TypeScript 6.0, not 7:** typescript-eslint supports TypeScript below 6.1 only.
- **Health `version`:** the backend package version (`truckwx.__version__`), so no extra
  environment variable is needed.
