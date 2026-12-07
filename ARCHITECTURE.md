# Architecture — Weather-Aware Truck Routing

| | |
|---|---|
| Status | v1, for the PM's stories |
| Inputs | `rule.md` (binding), `PRD.md` (§2, §3 and §7 binding), the Spotter brief (not committed) |
| Provider facts verified | 2026-12-05, against the official pages linked in §12 |

This document decides *how* the PRD is built. It does not restate the risk thresholds,
load rules, band boundaries or sort order: those are in rule.md §7. Where a verified
provider fact conflicts with a rule or a PRD target, §9 lists the conflict and the
amendment this design assumes. The PM or orchestrator should accept or reject each one
before the stories that depend on it start.

---

## 0. Decisions at a glance

| Concern | Decision |
|---|---|
| Routing | **TomTom Routing API** (Calculate Route): `travelMode=truck`, with per-point travel time and road numbers. Four calls start at once (route A alone, route A with `maxAlternatives=2`, and a via-point each side) and the answer is whatever is back within a 2.7 s budget, 4.5 s at worst (ADR-13); at most 5 HTTP requests a search. |
| Geocoding / autocomplete | **Geoapify Autocomplete**, limited to the US and the lower-48 bounding box. |
| Timezone from coordinates | **`timezonefinder` 9.x** (offline, on the backend). |
| Hourly forecast | **Open-Meteo Forecast API**. No key on the free tier. An optional paid key is a config switch. |
| Basemap | **OpenFreeMap `positron`** style (no key). CARTO Positron is the config fallback. |
| Map engine | **MapLibre GL JS**, lazy-loaded. The heatmap is a **custom WebGL2 layer** (one texture array holding all 49 hours; a slider tick changes one uniform). |
| Backend | Django 5.2 LTS + DRF on Python 3.12. Pure `domain` package. Thin clients built on `httpx`. `LocMemCache`; one Python function on Vercel (one gunicorn process with 8 threads in the Docker image). |
| Frontend | React 19 + TypeScript (strict) + Vite. React Aria Components, TanStack Query, Zustand, Zod 4, CSS Modules plus a typed token module. |
| Progressive loading | Three endpoints: `POST /routes` returns first; then `POST /assessments` and `POST /heatmap` run in parallel. Re-scoring calls `/assessments` again with the route set the browser already holds, so the routing API is not called again. |
| Hosting | **Vercel Hobby** (free, no card), one project at `https://truckwx.vercel.app`. The built SPA is static output on Vercel's CDN; Django runs as one Python function behind `/api/`. Same origin, so no CORS. The root `Dockerfile` (Django + WhiteNoise in one container) stays as the local and portable option. |
| CI | GitHub Actions running lint, types and tests for both projects, the bundle budget, and Playwright e2e against mocked APIs. |
| API keys the user must provide | `TOMTOM_API_KEY`, `GEOAPIFY_API_KEY`. Optional: `OPEN_METEO_API_KEY`. |

---

## 1. System overview

```mermaid
flowchart LR
  subgraph Browser
    UI[React SPA<br/>panel, form, results]
    MAP[MapLibre GL<br/>routes, checkpoints, truck]
    HM[Custom WebGL2<br/>heatmap layer]
    WK[Web Worker<br/>heatmap decode + texture pack]
    UI <--> MAP
    MAP --- HM
    WK --> HM
  end

  subgraph Vercel["Vercel project (one origin)"]
    WN[CDN static output<br/>SPA, hashed assets, brotli]
    API[Python function: DRF views<br/>validation + HTTP only]
    SVC[services<br/>orchestration, deadline, quota guard]
    DOM[domain<br/>pure: classify, sample, ETA, rank, explain]
    CL[clients<br/>tomtom, geoapify, open_meteo]
    C[(LocMemCache<br/>per function instance)]
    API --> SVC --> DOM
    SVC --> CL --> C
  end

  UI -- "GET /" --> WN
  UI -- "/api/v1/*" --> API
  CL -- truck routes --> TT[TomTom Routing]
  CL -- autocomplete --> GA[Geoapify]
  CL -- hourly forecast, POST batches --> OM[Open-Meteo]
  MAP -- vector tiles + style --> OFM[OpenFreeMap]
```

### 1.1 Request flow for one search (progressive loading, FR-23)

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser
  participant A as Django API
  participant T as TomTom
  participant O as Open-Meteo
  B->>A: POST /api/v1/routes {origin, destination}
  par four calls at once, answered within a 2.7 s budget (ADR-13)
    A->>T: calculateRoute truck, maxAlternatives=0 (route A)
  and
    A->>T: calculateRoute truck, maxAlternatives=2
  and
    A->>T: calculateRoute via a point left / right of the midpoint
  end
  T-->>A: alternatives if back in time, else route A + via routes back (late answers dropped)
  A-->>B: route set: geometry, cum_s per vertex, roads
  Note over B: stage "Checking weather at N checkpoints"<br/>route lines drawn now
  par checkpoints
    B->>A: POST /api/v1/assessments {routes, departure_at, load_lb, interval_mi}
    A->>O: POST batches of ≤100 points (cache misses only)
    O-->>A: hourly series
    A-->>B: checkpoints, summaries, ranking, explanation
  and heatmap
    B->>A: POST /api/v1/heatmap {routes, departure_at, load_lb, interval_mi}
    A->>O: POST batches for lattice nodes (cache misses only)
    A-->>B: lattice + 49 h × 4 layers levels/values (binary, base64)
  end
  Note over B: stage "Scoring routes" → results
```

- **Routes arrive first.** `/routes` makes only routing calls (at most about 3 s), so lines are
  on the map before any weather work starts. That meets NFR-P3 and the FR-23 AC: with
  weather mocked at 3 s, the lines appear at least 2 s before the cards fill in.
- **The browser holds the route set.** It is kept in memory for as long as the results are
  shown. `/assessments` and `/heatmap` receive it in the request body (§3.3). The
  routing API is therefore never called again when:
  - the **load** changes (FR-12): `/assessments` and `/heatmap` run again with the new
    `load_lb`, and the weather comes from the server cache;
  - the **interval** changes (FR-04): only `/assessments` runs again. New checkpoint
    positions may need new weather fetches, which NFR-P5 allows at up to 3 s cold.

  Holding the route set in the browser is required, not optional. TomTom's terms (§11.4)
  forbid caching results on a server to serve several users, so the backend keeps **no
  routing cache** (see §9, C-2).
- **Cancellation.** Every query has an `AbortSignal`. A new search cancels any
  `/routes`, `/assessments` or `/heatmap` still in flight (FR-05). Only the latest search
  key is rendered.
- **"Still working".** A 10 s client timer shows the slow-weather message (FR-23).

---

## 2. Backend

### 2.1 Layout

```
backend/
  pyproject.toml          # deps, ruff, mypy, pytest, coverage config
  uv.lock
  .env.example
  manage.py
  config/                 # settings.py, urls.py, wsgi.py (Django project)
  truckwx/
    domain/               # PURE: no Django, no httpx, no I/O, no now(); mypy --strict
      thresholds.py       # every brief number, once (rule.md §7)
      risk.py             # RiskLevel enum (value = A-15 score) + Classification
      classify.py         # wind/rain/snow bands, load rules, max-of, partial-data rule
      geometry.py         # haversine, cumulative miles, point-at-mile, RDP simplify
      sampling.py         # checkpoint mile marks + mile attribution (A-14)
      eta.py              # time-at-mile interpolation from the route time profile
      forecast.py         # HourlySeries, hour-slot alignment, horizon → UNKNOWN
      summary.py          # miles per level, average risk, worst, coverage, NT stretches
      recommend.py        # sort key, confidence / withheld / all-no-travel states
      explain.py          # deterministic templates (FR-14)
      lattice.py          # global heatmap lattice math (node ids ↔ lat/lon)
      units.py            # conversion constants (kg↔lb, m↔mi) — named, once
    clients/
      http.py             # shared httpx.Client factory: timeouts, one retry, typed errors
      errors.py           # UpstreamTimeout / Unavailable / RateLimited / BadResponse / NoRoute
      tomtom.py           # routing
      geoapify.py         # autocomplete
      open_meteo.py       # batched hourly forecast
      scenario.py         # FR-25 storm: Open-Meteo-shaped responses from a storm definition
    services/
      places.py           # autocomplete + timezone enrichment + cache
      routes.py           # call TomTom, via-point fallback, distinctness filter, A/B/C labels
      weather.py          # dedupe, cache, batch, concurrency, quota guard → HourlySeries map
      assessment.py       # sample → ETA → align → classify → summarise → rank → explain
      heatmap.py          # corridor polygon, lattice nodes, 49 h × 4 layers, encoding
      deadline.py         # per-request 25 s budget passed to every client call
      quota.py            # Open-Meteo minute/hour/day call counters in cache
    api/
      serializers.py      # input validation, output shapes
      views.py            # thin: validate → service → serialize
      errors.py           # DRF exception handler → {"error": {...}}
      throttling.py       # per-IP windows (NFR-R4)
      urls.py
  scenarios/winter_storm.json   # FR-25 storm definition (committed)
  tests/
    domain/  clients/fixtures/  services/  api/
```

The only Django app is `truckwx.api`. `domain`, `clients` and `services` are plain
packages, so the domain stays importable without Django and can be type-checked on its own.

### 2.2 Domain package (pure, 100% branch coverage, `mypy --strict`)

**`thresholds.py`** holds every number from the brief, as named `Final` constants:
- the band lower bounds for wind, rain and snow;
- the strict-">" upper bounds for rain and snow;
- the load-rule weights and wind bands;
- `CHECKPOINT_INTERVALS_MI = (10, 25, 50)` and `DEFAULT_INTERVAL_MI = 25`.

It is the only file that matches the rule.md §15 grep. Also defined here, as tunables,
because they are domain constants:
- `CORRIDOR_HALF_WIDTH_MI = 30` (A-11);
- `LOW_CONFIDENCE_UNKNOWN_SHARE = 0.10` (FR-13).

**`risk.py`**
- `class RiskLevel(IntEnum): LOW=0, MODERATE=1, HIGH=2, SEVERE=3, NO_TRAVEL=4`. The int
  value is the A-15 average-risk score, defined next to the enum as rule.md §7 requires.
- `UNKNOWN` is a separate sentinel, `Classification.level: RiskLevel | None`, so it can
  never take part in `max()` or averages by accident.
- `Classification` (frozen dataclass): `level`, `wind_level`, `rain_level`, `snow_level`,
  `drivers: tuple[Driver, ...]`, `load_escalated: bool`, `wind_load_escalated: bool`,
  `unknown_reason`.
  - `load_escalated`: a load rule raised the checkpoint's overall level (FR-10).
  - `wind_load_escalated`: a load rule raised the wind level, even when wind is not the
    driver or the result is UNKNOWN, so the detail can explain the wind level.
  - Construction rejects a `level` / `unknown_reason` mismatch: UNKNOWN always has a
    reason and a known level never does. `Classification.unknown(reason, ...)` is the one
    way services build an UNKNOWN result (e.g. `beyond_forecast_range`).

**`classify.py`**
- `classify_wind(mph, load_lb) -> (RiskLevel | None, escalated)`,
  `classify_rain(in_hr) -> RiskLevel | None`, `classify_snow(in_hr) -> RiskLevel | None`.
  Each returns `None` (wind: `(None, False)`) for a missing, non-finite or negative value,
  so invalid input never becomes a level.
- `classify(sample: WeatherSample, load_lb) -> Classification` takes the max (rule.md §7).
- **Partial data (FR-11):** if any variable's level is `None`, the result is NO_TRAVEL
  when the known variables already give NO_TRAVEL, and UNKNOWN otherwise.
- The heatmap's per-variable layers call the same three functions. Nothing re-implements a band.

**`geometry.py` and `sampling.py`: checkpoint sampler (FR-08)**
1. Input: the route's `[lon, lat]` vertices, the parallel `cum_s` (seconds from start)
   and the provider's `length_mi`.
2. Compute cumulative haversine miles per vertex. Scale them by
   `k = length_mi / geometric_length`, so mile markers line up exactly with the distance
   the provider reports and the UI shows.
   - `k` is expected within 1 ± 0.005 (FR-08 AC). A route outside that is logged and still
     served.
3. Mile marks: `0, N, 2N, … ≤ L`, plus `L` when `L − last > 0.01 mi`. So a 612 mi route at
   N = 25 gives 26 checkpoints (0 … 600, 612). Otherwise `L` replaces the last mark
   (600.005 mi gives 0 … 575, 600.005), so the last checkpoint is always the destination.
4. Position at a mile: binary-search the cumulative array, then interpolate linearly
   between the two vertices. This is road distance along the polyline, never a straight
   line between checkpoints.
5. **Attribution (A-14):** `attr[i] = (m[i+1] − m[i−1]) / 2`, with
   `attr[0] = (m[1] − m[0]) / 2` and `attr[n] = (m[n] − m[n−1]) / 2`.
   - The sum telescopes to exactly `L`. A property test asserts this within 1e-9.
   - Each checkpoint owns the half-open stretch `[mid(prev, i), mid(i, next))`, so the map
     can colour route stretches with the same boundaries.

**`eta.py` (FR-07)**
- `seconds_at_mile(profile, mile)` interpolates linearly within the `(mile, cum_s)` profile.
- The profile comes from TomTom's per-point `travelTimeInSeconds` (the `progress` array of
  `extendedRouteRepresentation=travelTime`), so speed differences along the road are kept.
  ETAs are never distance ÷ an assumed speed.
- `eta = departure + seconds`. ETAs are non-decreasing because the profile is
  non-decreasing; the client validates this on input.
- The last checkpoint's ETA equals `departure + duration_s`.

**`forecast.py`: hour alignment (FR-09, FR-19)**
- The "forecast hour containing" an instant `t` is the slot `[H, H+1)`, where
  `H = floor_hour_utc(t)`. Every US zone has a whole-hour offset, so the local hour is the
  same slot.
- Open-Meteo semantics, verified: precipitation and snowfall at timestamp `T` are the
  **sum over the preceding hour**, while `wind_speed_10m` is **instantaneous** at `T`.
  For slot `[H, H+1)`:
  - **rain** = `rain[H+1] + showers[H+1]` (in/hr; liquid only, A-02). `precipitation` is
    not used, because it includes snow water equivalent.
  - **snow** = `snowfall[H+1]`. With `precipitation_unit=inch`, Open-Meteo returns this in
    inches of snow depth (verified in a response header), so no cm→in conversion is
    needed.
  - **wind** = `max(wind_speed_10m[H], wind_speed_10m[H+1])`. This is the conservative
    value over the slot the truck is in. The detail card says "max of 2:00 and 3:00 PM
    forecasts".
  - **gust** = `wind_gusts_10m[H+1]` (preceding-hour max, display only, A-01).
- If `H` or `H+1` falls outside the series, the checkpoint is UNKNOWN with reason
  `beyond_forecast_range`. If the point's fetch failed, the reason is
  `forecast_unavailable`.

**`summary.py` (FR-12, FR-15)**
- Miles per level, including UNKNOWN; the levels sum to `L`.
- `avg_risk` = mile-weighted mean over known miles; `None` when no miles are known.
- `worst` level with its first mile and ETA; `coverage` = known ÷ `L`.
- `no_travel_stretches`: runs of adjacent NO_TRAVEL checkpoints, each with a mile range,
  an ETA window and causes.

**`recommend.py` (FR-13, FR-15)**
- Sort key per route, all rounded half up (one shared helper) before comparison:
  `(no_forecast, shown_mi(nt_mi), shown_mi(severe_mi), shown_mi(high_mi), avg_key,
  duration_s, label_index)`.
  - `shown_mi` rounds to 0.1 mi but keeps any nonzero amount at least 0.1 mi
    (`MIN_SHOWN_MI`), so a nonzero mile amount never shows or compares as zero.
  - `no_forecast` is `avg is None`: a route with no known mile sorts after every route
    with any forecast, whatever their No Travel, Severe or High miles (PRD A-16).
  - `avg_key` is the average risk `summarize` already rounded to 0.01, or `+inf` when
    `None`.
  - `label_index` keeps A/B/C order on a full tie.
- States:
  - `withheld` when every checkpoint of every route is UNKNOWN;
  - `low_confidence` when any route's shown UNKNOWN percentage (0.1% precision) is above
    10.0%;
  - `least_risk` when the best-ranked route has No Travel miles (`shown_mi` above 0), which
    changes the label from "Recommended" to "Least risk"; a route with No Travel miles is
    never "Recommended", even when a no-forecast route ranks below it.
- Returns the ranking and, for each pair (winner, other), the **deciding key**: the first
  key whose rounded values differ.

**`explain.py` (FR-14)**
- Pure templates keyed by deciding key:
  `no_forecast | no_travel | severe | high | avg_risk | duration | tie`. The `no_forecast`
  template states only that the route has no forecast and its travel time, so no sentence
  compares the weather of a route without forecast.
- Each template takes numbers that are **already rounded to display precision**:
  - miles: 0.1;
  - average risk: 0.01;
  - UNKNOWN share: the percentage at 0.1% the card shows (0% or 100% only when exact), also
    used to compare routes and for `low_confidence`;
  - durations: whole minutes, formatted "1 h 05 min";
  - times: formatted in the trip timezone.

  The API returns those same rounded numbers, so the card and the sentence cannot
  disagree.
- Reasons are built one per losing route, ordered by rank, and capped at 3.
- The coverage reason (FR-14) is added last and is **exempt from the cap**.
- The sentence that states the basis ("Based on 25-mi checkpoints and a 42,000 lb load")
  is always present.

**`lattice.py`** gives the global heatmap lattice: node `(i, j)` ↔
`(lat0 + i·Δ, lon0 + j·Δ)`. `Δ = HEATMAP_LATTICE_DEG = 0.5`, and the origin is fixed at
`(24.0, −125.0)`. Every search uses the same nodes, so weather cache keys are shared
across searches and across overlapping routes (§4).

Time is always passed in. Nothing in `domain` imports `datetime.now`, Django or `httpx`.
A test greps for this (`tests/domain/test_purity.py`).

### 2.3 Clients

All clients use one factory in `clients/http.py`:
- `httpx.Client(timeout=httpx.Timeout(connect=5, read=min(15, deadline.remaining()), write=5, pool=2))`;
- HTTP/1.1 keep-alive, with one shared client per upstream per process;
- the whole attempt, not only each read, is bounded on the wall clock: the client's httpcore
  network backend caps the name lookup, every connect (each address gets only what is
  left), TLS handshake, read and write to what is left of the attempt, because httpx
  restarts its timeout with every read and per address, has none for the lookup, and an
  upstream dripping its headers or body a byte at a time would otherwise never time out
  (NFR-P6). The lookup runs on a pool of 4 threads so it can be abandoned; a stalled one
  keeps its thread until the resolver answers, and one still queued is cancelled. While 4
  lookups are stalled, lookups for every upstream wait (each within its own attempt
  budget). Tests run it against real local sockets and a stalled resolver;
- **one retry**, and only for a timeout, 5xx or 429 (rule.md §8):
  - backoff `0.4 s × jitter`;
  - a 429 is retried only when `Retry-After` ≤ 2 s and the deadline allows it.

Typed exceptions come from `clients/errors.py`. Nothing outside `clients/` imports `httpx`
(enforced by a ruff `banned-api` rule).

| Client | Call | Unit handling (client layer only) |
|---|---|---|
| `tomtom.py` | `GET /routing/1/calculateRoute/{o}:{d}/json` with `travelMode=truck`, `vehicleCommercial=true`, `vehicleWeight={TRUCK_GROSS_KG}`, `vehicleLength/Width/Height` (53 ft trailer combo constants), `maxAlternatives=2`, `traffic=false`, `routeRepresentation=polyline`, `extendedRouteRepresentation=travelTime`, `sectionType=importantRoadStretch`, `sectionType=country` and `sectionType=ferry`, `avoid=borderCrossings` and `avoid=ferries`, `computeTravelTimeFor=none`. Route A alone: the same request with `maxAlternatives=0`. Via-point fallback: `{o}:{via}:{d}` with `maxAlternatives=0`, same parameters. | m → mi and kg ↔ lb through `domain/units.py` constants. Drops any route with a `FERRY` section, a non-US or no `COUNTRY` section, or a vertex outside the lower-48 rectangle (both avoids are only preferences: live, Isle Royale → Duluth still took the ferry); none left → `NoRouteFound`. Output: `RouteCandidate(coords, cum_s, length_mi, duration_s, roads)`. |
| `geoapify.py` | `GET /v1/geocode/autocomplete?text=…&filter=countrycode:us&limit=8&format=json` | None. The client keeps at most 5 results inside the lower-48 rectangle `-124.85,24.40,-66.88,49.39` (A-08). The rectangle is not sent upstream: as a `rect:` filter it made Geoapify take 8–10 s on street addresses against about 1 s without it (measured 2026-12-06). |
| `open_meteo.py` | `POST /v1/forecast` (form-encoded, verified working) with `latitude=…&longitude=…` lists of ≤ 100 points, `hourly=wind_speed_10m,wind_gusts_10m,rain,showers,snowfall`, `wind_speed_unit=mph`, `precipitation_unit=inch`, `timeformat=unixtime`, `timezone=GMT`, `forecast_days=8`. The host and `apikey` switch to `customer-api.open-meteo.com` when `OPEN_METEO_API_KEY` is set. | Units requested in mph and in/hr, so the factor is 1. The client asserts the response's `hourly_units` (`mph`, `inch`) and raises `UpstreamBadResponse` on a mismatch. |

**The cost of an Open-Meteo request is set by its location count** (verified: each
location costs at least one call, and 5 variables × 8 days gives a weight of 1). A batch of
100 points therefore costs 100 calls. More than 5 concurrent requests from one client get
a 429.

### 2.4 Services, concurrency, caching, quotas

**Cache backend:** `django.core.cache.backends.locmem.LocMemCache` with
`MAX_ENTRIES=30_000`.
- In the Docker image gunicorn runs **1 worker × 8 threads** (`gthread`), so one in-process
  cache is shared by every request. The Open-Meteo concurrency semaphore and the quota
  counters are also process-global, which is what makes them exact.
- **On Vercel (the deployed host) all of these are per function instance.** A warm instance
  serves request after request, so at demo traffic one instance usually holds the cache.
  Under load or after a cold start there can be several, each starting empty: hit rates
  drop, and the quota guard, semaphore and throttle each hold per instance (up to N × the
  limit with N instances). Two or more busy instances can exceed Open-Meteo's
  5-concurrent limit (3 slots each); the extra requests get a 429, which marks only their
  chunk `Failure("quota")`, so those checkpoints become UNKNOWN. Accepted for a demo; a shared store (e.g. Redis from the Vercel
  Marketplace) is the upgrade if review-day traffic needs exact counters.
- A restart or a new instance starts with an empty cache, which costs only cold-search
  latency.
- Redis is not used: it would be another service and another bill, and one process is
  enough for a demo's load.

| Cache key | Value | TTL | Why |
|---|---|---|---|
| `wx:v1:{lat:.2f},{lon:.2f}` | full 8-day `HourlySeries` (5 × float32 arrays + start epoch, about 4 KB) | 30 min (NFR-R2) | One entry serves any departure, load or interval. Lattice nodes and checkpoints share the namespace. |
| `geo:v1:{sha1(normalized q)}` | up to 5 places, each with its IANA zone | 24 h (NFR-R2) | Geoapify's terms have no caching clause. |
| `quota:om:{m\|h\|d}:{window}` | spent-call counter (`cache.incr`) | 60 s / 1 h / 24 h | Quota guard. |
| DRF throttle history | timestamps | window | NFR-R4. |
| *(none for routing)* | — | — | TomTom's terms forbid shared caching. The browser holds the route set instead. |

Coordinates are rounded to 0.01° (about 1 km) for checkpoint keys. That is finer than every
model Open-Meteo blends (HRRR 3 km, GFS about 13 km), so rounding never changes which grid
cell is used. Lattice nodes are already at 0.5° steps.

**`services/weather.py`: `get_series(points, deadline) -> dict[key, HourlySeries | Failure]`**
1. Normalise and dedupe the keys, then serve cache hits.
2. Split the misses into chunks of ≤ 100 and run them on a module-level
   `ThreadPoolExecutor(max_workers=3)` behind a `threading.BoundedSemaphore(3)`. That stays
   under Open-Meteo's 5-concurrent limit even when `/assessments` and `/heatmap` overlap.
3. Before each chunk, the **quota guard** reserves `len(chunk)` calls against free-tier
   windows of 600/min, 5,000/h and 10,000/day, with a 10% safety margin. These are
   per-IP on Open-Meteo's side and verified. If a window is full, the chunk is not sent:
   its points become `Failure("quota")`.
   - **The heatmap leaves its own search's checkpoints their room** (ADR-07, §4.1).
     `/heatmap` checks the guard at a stricter 70% and also holds back the calls the same
     search's checkpoints still need: those not cached and not in flight. The count is
     taken at each chunk's reservation, under the quota lock every reservation takes, so
     checkpoint calls reserved a moment earlier count once, as spent. Each heatmap chunk
     must leave that many calls free under the checkpoints' 90%, so whichever request
     reserves first, even both at once, the heatmap cannot make those checkpoints UNKNOWN
     and the recommendation keeps priority over the visual layer. A heatmap chunk is cut
     to the calls that fit, keeping its first (nearest) nodes.
   - **One fetch per point.** A point another request is fetching is waited for, not
     fetched again (one process, ADR-09); planning counts it as free.
4. A failed chunk (timeout, 5xx, 429 after the one retry) marks only its points as
   `Failure`. The checkpoints become UNKNOWN (FR-11, NFR-R3), and the request still
   succeeds.

**`services/routes.py` (FR-06)**
1. Four TomTom calls start at once, on a per-request pool of threads sharing the one
   keep-alive client, each capped to the deadline (ADR-13):
   - route A alone (`maxAlternatives=0`, about 1 s);
   - route A with two alternatives (`maxAlternatives=2`, 2.3–6.6 s measured);
   - one call per side through a via-point at the O–D midpoint, offset perpendicular by
     ±20% of the O–D distance (clamped to 40–200 mi), with `maxAlternatives=0`.
   - The answer is due at `ROUTES_BUDGET_S` = 2.7 s after the request starts (NFR-P3's
     3 s, less about 0.3 s for our processing). Alternatives back within the budget are
     preferred; otherwise route A and the via routes already back are the answer. Calls
     not back by the budget are dropped, never waited for, and not prepared once the
     search has answered. If route A is not back by the budget, the first main call to
     answer is used, up to the cap.
   - Grace: one route is no comparison. With fewer than `MIN_ROUTES` = 2 distinct routes
     at the budget, the calls still in flight (alternatives, via-points, a retry already
     started) are waited for until there are 2, the alternatives answer, or
     `ROUTES_GRACE_CAP_S` = 4.5 s; then the answer is what is there, with the notice
     below. With 2 or more at the budget nothing changes.
   - Hard cap: `ROUTES_GRACE_CAP_S` ends every search. With no main route by then, the
     distinct via routes already back are the answer; with none, and a main call still
     out, the search is `UpstreamTimeout` → 504 `upstream_timeout` `{"upstream":
     "routing"}` at about 4.5 s whatever the via calls returned, never the 25 s
     `search_deadline_exceeded`.
   - US only, no ferries (A-08): `avoid=borderCrossings` keeps the main call in the US,
     but a via-point across the border forces a crossing, and `avoid=ferries` is only a
     preference. So `tomtom.py` drops any route with a ferry section, a non-US country
     section, no country section, or a vertex outside the lower-48 rectangle. A via try
     whose route is dropped counts as a failed try (it is retried like a via-point with
     no route); a main call with no route left is `NoRouteFound` → 422 `no_route`,
     raised as soon as either main call gets it, without waiting for the other.
2. Drop candidates slower than 1.5 × the fastest.
3. Drop near-duplicates. Overlap is the share of a route's length within 0.1 mi of the
   other (both resampled every 0.1 mi; a grid of 0.1 mi cells answers "is it near"). Two
   routes are duplicates when either one's share is > 90%; the scan stops as soon as a
   pair is ruled distinct.
4. Candidates are taken in order: the main calls' routes first, then first via tries, then
   the retry; each by duration. Via routes only fill a gap. If the alternatives give 3 in
   time, the via calls are not waited for and their answers are dropped.
   - If fewer than 3 remain once all four calls are back, one side whose via route was
     dropped (or failed) is retried once at ±25% (clamped to 80–300 mi, so always further
     out than the first try): a side whose try errored goes before one that only found a
     duplicate, then left before right. It only starts if the budget still has as long
     left as the first round took; an answer after the budget is dropped.
   - At most 5 TomTom HTTP requests per search, the shared client's retries included
     (NFR-R5). The four first calls leave one spare request: route A's client retry
     (timeout, 5xx or 429 with `Retry-After` ≤ 2 s; rule.md §8) or the via retry,
     whichever asks first. The alternatives and via calls never retry in the client.
   - Errors (review round 4): a search fails only when no route was kept. Any route kept
     (route A, the alternatives or a via route) is the answer; a call that failed, was
     cut off or is still out only makes the notice `fewer_routes_in_time`. With none
     kept: a main call still out at the cap → 504 routing timeout; every call failed →
     route A's own error (502, or 503 with `Retry-After` for a 429). Each side keeps only
     its latest attempt's error, so a retry that answers (with a route or an honest "no
     route") clears the side's earlier failure.
   - Notice when fewer than 3 (FR-06, A-17): `fewer_routes`, "Only N distinct routes
     exist between these places.", only when every call answered (the alternatives were
     used, both via-points and any retry started are back, and no side's latest try
     failed). If a call was still out, dropped at the budget or the cap, or failed, it is
     `fewer_routes_in_time`, "Showing the N routes found in time; more may exist."
5. Label the survivors **A, B, C by ascending duration**. `roads` = the two longest
   `importantRoadStretch` road numbers ("I-40 W").
6. Simplify the geometry with RDP at 30 m, keeping each vertex's `cum_s`, so the browser
   payload is about 2–4k vertices per 1,000 mi route.
7. No route: TomTom's no-route error response → `NoRouteFound` → `422 no_route`. The
   client test pins the exact error body from the docs.

**Truck profile (refines A-18; see §9 C-3):**
- Routes are always computed for a **fully loaded 80,000 lb gross** tractor-trailer
  (`TRUCK_GROSS_LB`, converted to kg in the client), not the user's cargo.
- The routes are then valid for any cargo the app accepts. They do not change when load
  changes, which FR-04, FR-05 and FR-12 require.
- Load weight drives risk only.

**`services/deadline.py`:** a `Deadline(25 s)` is created per request and passed down.
Every client timeout is capped to the time remaining, and on expiry the request raises
`SearchDeadlineExceeded` → `504`. Gunicorn's `--timeout 30` sits behind it as a backstop.
Place search has its own, shorter budget because the user is typing while it runs:
`Deadline(10 s)` and at most 8 s per attempt phase (`PLACES_DEADLINE_S` and
`PLACES_ATTEMPT_TIMEOUT_S` in `services/deadline.py`). The cap covers Geoapify's slowest
measured answer (a bare street address, 6.6–7.6 s); a quick failure still gets its retry,
and a hung Geoapify answers `504 upstream_timeout` with
`{"upstream": "geocoding"}`; the place service maps a spent places deadline to the same
error, since the geocoding call is all it covers.

### 2.5 Error model (rule.md §6)

Every non-2xx response has the shape
`{"error": {"code": "<snake_case>", "message": "<user-facing>", "details": {…}?}}`.

| Cause | HTTP | `code` | `details` |
|---|---|---|---|
| Serializer validation | 400 | `invalid_input` | `{"fields": {"load_lb": ["Must be 0–80,000 lb."]}}` |
| Departure outside now−15 min … now+48 h | 400 | `invalid_input` | field error on `departure_at` |
| Origin ≈ destination (< 1 mi) | 400 | `same_place` | — |
| JSON body over 2 MB (checked from `Content-Length` before parsing; a full route set is about 1.1 MB) | 413 | `body_too_large` | — |
| TomTom: no route | 422 | `no_route` | — |
| Upstream timeout | 504 | `upstream_timeout` | `{"upstream": "routing"}` |
| Upstream 5xx / bad response | 502 | `upstream_unavailable` | `{"upstream": "geocoding"}` |
| Upstream 429 or our quota guard (routing/geocoding/heatmap) | 503 | `upstream_quota_exhausted` | `{"upstream": "weather", "retry_after_s": 42}` + `Retry-After` |
| Our per-IP throttle | 429 | `rate_limited` | `{"retry_after_s": 37}` + `Retry-After` |
| 25 s deadline | 504 | `search_deadline_exceeded` | — |
| Unexpected exception | 500 | `internal_error` | — (logged with a request id; never for upstream failures) |

- The weather client failing inside `/assessments` is **not** an error. It produces UNKNOWN
  checkpoints plus a `partial_data` block, and the response is still 200.
- Every error path has an API test (rule.md §12).

**Throttling (NFR-R4):** custom `WindowRateThrottle` subclasses, keyed by client IP. On
Vercel the function gets the client's public IP in `X-Forwarded-For` (`X-Real-IP` carries
the same value). Vercel documents that it overwrites `X-Forwarded-For` and does not forward
client-supplied addresses, to stop spoofing. Set DRF `NUM_PROXIES=1`: DRF then takes the
last address in the header, which is Vercel's value whether Vercel replaced the header or
appended to it. STORY-07 adds a test that a spoofed leading address is ignored. The
throttle history lives in the per-instance cache (§2.4).

| Scope | Limit |
|---|---|
| `routes` | 30 / 10 min |
| `assessments` + `heatmap` | 240 / 10 min (re-scores are cheap) |
| `places` | 300 / 10 min |

### 2.6 Timezones

- `services/places.py` adds `timezone` to every suggestion using
  `timezonefinder.TimezoneFinder(in_memory=True).timezone_at(lng=, lat=)`. The finder is
  created once at import.
- `timezonefinder` 9.2.0 is current on PyPI, requires Python 3.12+, and has full-resolution
  boundaries. It was chosen over `tzfpy`, whose simplified polygons are less accurate
  near borders.
- The trip timezone is the origin's zone (A-12). The API receives and returns ISO 8601
  instants with an offset. Display strings are formatted by the frontend with `Intl`, in the
  zone the API sends.

---

## 3. API contract (`/api/v1`)

These rules apply to every endpoint:
- JSON, UTF-8. Gzip through `GZipMiddleware` for API responses; WhiteNoise
  precompresses static files (brotli and gzip).
- Units are in the field names: `_mi`, `_mph`, `_in_hr`, `_lb`, `_s`.
- Instants are ISO 8601 with offset, in the trip timezone (A-12).
- Risk levels are strings: `LOW|MODERATE|HIGH|SEVERE|NO_TRAVEL|UNKNOWN`.

The frontend validates every response with Zod before use (rule.md §9).

### 3.1 `GET /api/v1/health`
```json
{"status": "ok", "version": "a1b2c3d",
 "upstreams": {"routing": "configured", "geocoding": "configured",
               "weather": "configured_free"}}
```

### 3.2 `GET /api/v1/places?q=dall`
`q`: 3–100 characters, otherwise `400`. Returns at most 5 results, lower-48 only.
```json
{"results": [
  {"id": "geoapify:51a3…", "label": "Dallas, TX, USA", "name": "Dallas",
   "region": "TX", "lat": 32.7763, "lon": -96.7969, "timezone": "America/Chicago"}
]}
```

### 3.3 `POST /api/v1/routes`
Request:
```json
{"origin": {"lat": 32.7763, "lon": -96.7969, "label": "Dallas, TX"},
 "destination": {"lat": 39.7392, "lon": -104.9849, "label": "Denver, CO"}}
```
Response `200`:
```json
{"routes": [
   {"id": "A", "roads": ["US-287 N", "I-25 N"], "length_mi": 793.6,
    "duration_s": 46980,
    "coordinates": [[-96.79690, 32.77630], [-96.80211, 32.78944]],
    "cum_s": [0, 61]}
 ],
 "notice": null,
 "profile": {"mode": "truck", "gross_weight_lb": 80000},
 "attribution": "Routing © TomTom"}
```
- `coordinates` is `[lon, lat]` rounded to 5 dp. `cum_s` runs parallel to it.
- `notice` is `{"code": "fewer_routes", "message": "Only 2 distinct routes exist between these places."}`
  when fewer than 3 routes are found and every routing call answered, or
  `{"code": "fewer_routes_in_time", "message": "Showing the 2 routes found in time; more may exist."}`
  when a call did not answer in time or failed (§2.4).
- The browser sends this route set back unchanged in the next two calls. The server
  validates it:
  - ≤ 3 routes;
  - ≤ 10,000 vertices each;
  - `cum_s` non-decreasing and the same length as `coordinates`;
  - body ≤ 2 MB.

### 3.4 `POST /api/v1/assessments`
Request:
```json
{"routes": [ /* route set from 3.3, minus attribution */ ],
 "departure_at": "2026-12-08T08:00:00-06:00",
 "timezone": "America/Chicago",
 "load_lb": 42000,
 "interval_mi": 25,
 "scenario": null}
```
- `interval_mi ∈ {10, 25, 50}`.
- `load_lb` is an integer from 0 to 80,000.
- `scenario` is `null` or `"winter_storm"`.

Response `200` (abridged: one route, one checkpoint):
```json
{"basis": {"interval_mi": 25, "load_lb": 42000, "departure_at": "2026-12-08T08:00:00-06:00",
           "timezone": "America/Chicago", "scenario": null},
 "routes": [{
   "id": "A",
   "summary": {
     "length_mi": 793.6, "duration_s": 46980,
     "departure_at": "2026-12-08T08:00:00-06:00", "arrival_at": "2026-12-08T21:03:00-06:00",
     "miles_by_level": {"NO_TRAVEL": 0.0, "SEVERE": 37.5, "HIGH": 50.0, "MODERATE": 75.0,
                        "LOW": 606.1, "UNKNOWN": 25.0},
     "avg_risk": 0.36, "coverage": 0.968,
     "worst": {"level": "SEVERE", "mile": 200.0, "at": "2026-12-08T11:24:00-06:00"},
     "no_travel_stretches": [],
     "badges": ["RECOMMENDED"]
   },
   "checkpoints": [{
     "index": 8, "mile": 200.0, "attributed_mi": 25.0,
     "lat": 34.98112, "lon": -101.91877, "eta": "2026-12-08T11:24:00-06:00",
     "level": "SEVERE",
     "forecast_hour": {"start": "2026-12-08T11:00:00-06:00", "end": "2026-12-08T12:00:00-06:00"},
     "weather": {"wind_mph": 47.2, "gust_mph": 61.0, "rain_in_hr": 0.0, "snow_in_hr": 0.12},
     "levels": {"wind": "SEVERE", "rain": "LOW", "snow": "LOW"},
     "drivers": [{"variable": "wind", "value": 47.2, "unit": "mph", "level": "SEVERE",
                  "load_rule": false}],
     "driver_text": "Wind 47 mph → Severe",
     "unknown_reason": null
   }]
 }],
 "recommendation": {
   "state": "RECOMMENDED",
   "route_id": "B", "ranking": ["B", "A", "C"], "low_confidence": false,
   "deciding": [{"winner": "B", "other": "A", "key": "severe"}]
 },
 "explanation": {
   "headline": "Route B avoids 37.5 mi of Severe wind on Route A.",
   "reasons": [
     "Route A has Severe wind near mile 200 (Tue 11:24 AM CST); Route B has none.",
     "Route B is 22 min longer.",
     "Route C has 12.5 mi more High-risk weather than Route B."
   ],
   "basis": "Based on 25-mi checkpoints and a 42,000 lb load."
 },
 "partial_data": {"unknown_checkpoints": 1, "unknown_mi": 25.0},
 "attribution": "Weather data by Open-Meteo.com (CC BY 4.0)"}
```
- `recommendation.state` is one of `RECOMMENDED | LEAST_RISK | WITHHELD`.
- `unknown_reason` is one of `forecast_unavailable | beyond_forecast_range | null`.
- Numbers are pre-rounded to display precision (§2.2, `explain.py`).

### 3.5 `POST /api/v1/heatmap`
Request: the `/assessments` body, `{routes, departure_at, timezone, load_lb, interval_mi,
scenario}`. The corridor uses the routes' coordinates; `routes` and `interval_mi` give the
checkpoint calls the heatmap leaves free (§4.1).

Response `200`:
```json
{"lattice": {"lat0": 24.0, "lon0": -125.0, "step_deg": 0.5,
             "i_min": 18, "j_min": 40, "rows": 12, "cols": 44},
 "nodes": "<base64 Uint16 LE: local cell index i*cols+j, N entries>",
 "hours": [{"offset_h": 0, "slot_start": "2026-12-08T08:00:00-06:00"}],
 "levels": "<base64 Uint8: [layer 4][hour 49][node N]; 0..4 levels, 5 UNKNOWN>",
 "values": "<base64 Int16 LE: [var 4][hour 49][node N]; wind,gust ×10 mph; rain ×1000 in/hr; snow ×100 in/hr; -32768 = missing>",
 "corridor": {"type": "MultiPolygon", "coordinates": []},
 "coverage": {"nodes": 262, "unknown_nodes": 0, "partial": false, "retry_after_s": null},
 "attribution": "Weather data by Open-Meteo.com (CC BY 4.0)"}
```
- `hours` has 49 entries, at `offset_h` 0…48 from departure. Each `slot_start` is the
  forecast-hour slot that contains `departure + offset_h`.
- Layers are ordered `overall, wind, rain, snow`. The backend classifies every one with the
  user's load (FR-19), so the frontend never classifies.
- `corridor` is the union of 30 mi buffers around the shown routes. It is computed in an
  equal-area projection (EPSG:5070 via `pyproj`, buffered with `shapely`) and simplified to
  0.5 mi. The frontend clips to it.
- `lattice.step_deg` is 0.5, 1.0 or 2.0: the step the node count and the quota allowed
  (§4.1). The frontend labels a step above 0.5 as a coarser heatmap.
- `coverage.unknown_nodes` counts nodes with an UNKNOWN overall level in at least one hour.
  `coverage.partial` is true when some of them are UNKNOWN only because the quota had no
  room this minute; `coverage.retry_after_s` is then the seconds until one refresh can fill
  them (`null` when not partial). The frontend labels a partial heatmap and refreshes it
  once after that wait.

---

## 4. Heatmap design

### 4.1 Grid and point budget

These estimates come from a script, at 38°N. "Union" means the three corridors combined;
"cells" counts lattice cells that intersect the union.

| Lattice | Cell size | 1,000 mi trip: union area / cells | 1,500 mi trip: cells |
|---|---|---|---|
| 0.25° | 17 × 14 mi | ≈ 100k mi² / ≈ 740 | ≈ 1,100 |
| **0.5°** | 35 × 27 mi | ≈ 100k mi² / **≈ 260** | **≈ 390** |

The weather budget sets the spacing. Each Open-Meteo location costs one call (verified),
and the free tier allows 600 calls per minute and 10,000 per day per IP.

| Search (cold cache) | Checkpoints (3 routes) | Lattice nodes | Open-Meteo calls |
|---|---|---|---|
| 1,000 mi, 25 mi interval (NFR reference) | ≈ 124 | ≈ 260 | **≈ 384**, fits in one minute |
| 1,500 mi, 25 mi | ≈ 184 | ≈ 390 | ≈ 574 |
| 1,500 mi, 10 mi (worst case) | ≈ 454 | ≈ 390 | ≈ 844, over 600/min |

- **Decision:** a **0.5° global lattice**. A step serves at most `HEATMAP_MAX_NODES = 400`
  nodes, so a cold corridor at the cap fits the heatmap's 420-call share of one free-tier
  minute. The coarser steps are 1.0° and 2.0°; each keeps every other node of the one
  before, so cache keys are shared. The response gives the step in `lattice.step_deg`.
- A 0.25° grid would quadruple the cost and allow only about 10 cold searches a day.
  0.5° (about 30 mi) matches the 30 mi corridor half-width, and the shader blends colours
  smoothly between cells (§4.4).
- **The step adapts to the quota (amended in the STORY-10 review, ADR-07).** A user never
  waits 30–60 s for the heatmap, and the heatmap never makes its own search's checkpoints
  UNKNOWN:
  - Room = `min(heatmap share (70%) left, checkpoint share (90%) left − this search's
    checkpoint calls)` per window. The checkpoint calls come from the request's routes and
    `interval_mi`, minus points already cached or in flight (§2.4).
  - `/heatmap` serves the finest of 0.5° → 1.0° → 2.0° whose node count fits the cap and
    whose uncached nodes fit the room, read after that step's geometry.
  - Nodes are fetched nearest the routes first, and each heatmap chunk is cut to the room
    left when it is reserved (§2.4). If the minute cannot hold the step, at planning or
    because a reservation landed meanwhile, the farthest nodes are left UNKNOWN (the
    missing-weather encoding) and the answer is `200` with `coverage.partial: true` and
    `retry_after_s` (the minute's rollover) for one refresh.
  - `503 upstream_quota_exhausted` remains only when the hour or day window cannot hold the
    chosen step (whatever the minute's room), when the minute has no room for one node and
    no node is cached or being fetched, or when every node is refused (another search took
    the room, or an Open-Meteo 429). A repeat in a spent minute (a load change, a second
    heatmap of the same search) serves its cached or in-flight nodes as a partial.
    Every `retry_after_s` is capped at an hour, a partial's as a 503's.
  - **The recommendation always goes first**, now by construction: every heatmap chunk must
    leave the held-back checkpoint calls free, counted when it is reserved, so whichever
    request reserves first, or both at once, the same search's checkpoints still fit their
    90% and the heatmap gets what is left. Another search can still use the shared per-IP
    minute (R1).
  - Examples, one cold minute: Dallas → Denver at 10 mi (196 checkpoints, 165 nodes) is
    whole at 0.5° in either order. Seattle → Miami at 25 mi (349 checkpoints; 817, 277 and
    109 nodes at 0.5°, 1.0° and 2.0°) is whole at 2.0° when the heatmap reserves first
    (349 + 109 ≤ 540); after the checkpoints, or with both sent at once, it has
    420 − 349 = 71 calls, so it is partial at 2.0° (the 71 nearest of 109 nodes) with a
    refresh after the minute.
- **Warm searches cost 0 calls.** Cached lattice nodes are shared by every search through
  the same area for 30 min, and the reference trips overlap a lot.
- The free tier therefore supports **about 25 fully cold reference searches a day**.
  NFR-R5's target of ≥ 200 cannot be met by any free hourly-forecast source at this point
  density (§9 C-1). Setting `OPEN_METEO_API_KEY` (Standard, €29/mo, 1M calls/month,
  no minute/hour/day caps) raises that to about 85 cold searches a day without code changes.

### 4.2 Fetch and latency budget

| Step | Cold | Warm |
|---|---|---|
| `/routes` (4 TomTom calls in parallel; at most 5 HTTP requests with any retry) | p50 ≤ 2.7 s budget + ≤ 0.3 s processing; hard worst case 4.5 s: the cap ends every search, a 504 routing timeout when no route is back (TomTom takes 2.3–6.6 s for alternatives, about 1 s for one route). Live 2026-12-06, 8 trips: median 2.74 s, max 3.98 s | same; routing is never cached |
| `/assessments`: 124 points = 2 chunks run in parallel (verified: about 0.9 s per 100 points) | 1.0–1.5 s | < 150 ms |
| `/heatmap`: 260 nodes = 3 chunks, sharing the 3-slot semaphore with the checkpoint chunks | 1.5–2.5 s | < 300 ms |
| Classification for heatmap: 260 × 49 × 4 ≈ 51k scalar calls | ≈ 100 ms | ≈ 100 ms |
| **Submit → full result** | **≈ 4–5.5 s** (NFR-P4: p50 ≤ 6 s) | **≈ 1.2–3.3 s** (routing-bound; see §9 C-2) |

### 4.3 Payload

Payload size for N = 260 nodes:

| Part | Size |
|---|---|
| `levels` (4 × 49 × 260 bytes) | 51 KB |
| `values` (4 × 49 × 260 × 2 bytes) | 102 KB |
| base64 overhead | +33% |
| corridor polygon | ≈ 15 KB |
| **Total raw** | ≈ 220 KB |
| **Total gzip** (levels compress well) | ≈ 90–120 KB |

The largest response (N = 400, the cap) is ≈ 200 KB gzip. Both are under NFR-P8's 500 KB.

### 4.4 Rendering at 60 fps

**Rejected options:**
- **MapLibre's `heatmap` layer:** it draws kernel density, not a classified field, so it
  would misstate risk.
- **GeoJSON cells with per-hour properties:** changing a data-driven paint expression or
  filter on each tick re-lays-out the tiles off the main thread, which takes more than a
  frame.
- **49 raster layers:** about 50 MB of textures.
- **deck.gl:** about 250 KB more gzip in the map chunk, and its layer descriptors are
  rebuilt every tick.

**Decision: a MapLibre `CustomLayerInterface` with WebGL2**, created once on map load:
1. **Decode off the main thread.** The heatmap response goes to a Web Worker. The worker
   decodes the base64, packs a `rows × cols × 49` **`TEXTURE_2D_ARRAY` (`RGBA8UI`)**
   (R = overall, G = wind, B = rain, A = snow; 255 = outside the corridor / no data), and
   triangulates the corridor polygon with `earcut` into Mercator coordinates. It transfers
   the `ArrayBuffer`s back. For 44 × 12 × 49 cells that is about 100 KB of GPU memory.
2. **Upload once per heatmap response:** `texImage3D` plus a vertex buffer for the mesh.
   This runs on a new search or a load change, never on a slider tick.
3. **Fragment shader:**
   - inverse-Mercator to lat/lon, then lattice coordinates;
   - fetch the texels of the four nearest cells for the current `uHour` (and `uHourPrev`
     during a cross-fade), then the chosen channel (`uVariable`);
   - map levels to colours through a 6×1 palette texture built from the risk tokens;
   - show each node's exact level colour across the core of its cell (FR-19: the colours
     mean what the checkpoint colours mean and match the nearest-node hover), and blend
     the **colours**, never the levels, only in a band of ±`heatBlendHalfWidth` (0.33
     cell) around the midline between two nodes. A node's weight falls with smoothstep
     over a rounded distance (the cube root of |dx|³ + |dy|³, in cells), so a lone node
     draws a rounded patch rather than a rectangle. No in-between class is invented, and
     the field has no hard steps at zoom 5–8;
   - UNKNOWN/no-data texels render a diagonal hatch from `gl_FragCoord`, never a Low colour;
   - No Travel texels carry sparse round dots from `gl_FragCoord`, lightened toward the
     surface token at low strength, so the worst level is not told by hue alone. The dots
     show only where the No Travel node holds at least half the blend weight (smoothstep
     over a 0.5 to 0.8 share), so a neighbouring cell never carries them;
   - premultiplied alpha at `uOpacity` (token).
4. **Slider tick:** the store sets `uHour`, the custom layer reads it in `render()`, and
   `map.triggerRepaint()` runs. That is O(1) CPU, with no allocation, no layer change and no
   React render.
   - The 150 ms cross-fade (PRD §4.4) animates `uMix` with `requestAnimationFrame`. Under
     `prefers-reduced-motion`, `uMix = 1` at once.
5. **Variable switch and on/off toggle:** a uniform, and `visibility` of the custom layer.
   No network request.
6. **Hover:** throttled to one per frame. Mouse lat/lon → `(i, j)` by arithmetic →
   typed-array lookup of the levels and values. The tooltip is a single DOM node updated
   through a ref, not React state.
7. **Draw order:** the layer is inserted `beforeId` the basemap's first symbol layer
   (`firstSymbolLayer`), so it sits above the basemap's fills and lines and below its
   labels, the routes and the markers (PRD §4.3): place names stay readable over the field.
   STORY-15: add the route line layers `beforeId` that same symbol layer, as the dev
   harness does. Each layer inserted there lands above those inserted before it, so the
   routes draw over the heatmap and under the place names. The harness's line and casing
   widths grow with zoom (`tokens.mapLayer.routeWidthPx` and `routeCasingWidthPx`: half
   width at zoom 3 and below, full width from zoom 6), since at a whole-trip view the 60 mi
   corridor is a few pixels wide; STORY-15 should keep that rule for the real routes.

**Why this holds 60 fps:**
- A tick does under 0.1 ms of JS.
- The GPU work is one draw of about 2–5k triangles. Each fragment does ≤ 8 texel fetches
  over the corridor's screen area, well inside a 16.7 ms frame on integrated GPUs.
- MapLibre v5+ requires WebGL2 anyway. Without WebGL the FR-24 fallback applies.

**Truck marker (FR-20):**
- A `maplibregl.Marker` (a DOM element, updated synchronously with `setLngLat`) on the
  selected route.
- Its position is found by binary search on `cum_s` for `t = slider_offset × 3600`, then
  linear interpolation.
- Below 0 it shows "Departing"; at or after `duration_s` it shows "Arrived" at the
  destination.

---

## 5. Frontend

### 5.1 Stack

| Concern | Choice | Reason |
|---|---|---|
| Build | Vite, React 19, TypeScript `strict` + `noUncheckedIndexedAccess` | rule.md §9 |
| Map | `maplibre-gl` (current major), loaded with `React.lazy` / dynamic `import()` | Open source, so no Mapbox token or licence. Kept out of the initial bundle. |
| Basemap | `VITE_MAP_STYLE_URL`, default `https://tiles.openfreemap.org/styles/positron` | No key, no view limits, a muted light style. On load, a few layer paints are overridden from tokens to desaturate further. |
| Accessible widgets | `react-aria-components` (ComboBox, Slider, ToggleButtonGroup, DateField/TimeField, Switch, Dialog) | WAI-ARIA combobox, slider keys (arrows, Page, Home, End) and focus management for free. Tree-shaken per component. |
| Dates / zones | `@internationalized/date` (`ZonedDateTime`, `toZoned(…, 'earlier')`) | DST gap detection, fall-back first occurrence (FR-02), wall-clock kept on zone change |
| Server state | `@tanstack/react-query` | `AbortSignal` cancellation, keyed caching (switching load back to a previous value is instant), retries off for 4xx |
| Client state | `zustand` | Selector subscriptions. The map controller subscribes **outside React** (`store.subscribe`). |
| Validation | `zod` v4 | Schemas in `src/api/schemas.ts`. Types come from `z.infer`, defined once. |
| Styling | CSS Modules + CSS custom properties generated from `src/design/tokens.ts` | One token source, available to both CSS and the WebGL/MapLibre paint code |
| Animation | None (CSS transitions and the WAAPI with token durations; MapLibre camera options) | No library needed for ≤ 150 ms purposeful motion |
| Triangulation | `earcut` (~3 KB, in the worker) | Corridor mesh |

### 5.2 State and data flow

- **`useTripForm` (zustand):** origin and destination (a resolved place or raw text),
  departure (`ZonedDateTime`), `loadLb`, `intervalMi`.
- **`useView` (zustand):** `selectedRouteId`, `hoveredRouteId`, `hoveredCheckpoint`,
  `sliderHour`, `heatVariable`, `heatVisible`, `legendCollapsed` (persisted to
  `sessionStorage`).
- **Queries:**
  - `['routes', o, d]`;
  - `['assessment', routesKey, departure, load, interval, scenario]`;
  - `['heatmap', routesKey, departure, load, scenario]`.

  `routesKey` is the routes query's data timestamp. The two dependent queries are
  `enabled` once routes resolve.
- **Stale state (FR-05):** a selector compares the form to the inputs of the last
  successful search. Origin, destination or departure differ → stale banner. Load or
  interval differ → the dependent query keys change, which triggers an automatic re-score.
- **Map updates:**
  - `MapController` is a plain TS class held in a `useRef`.
  - It creates every source and layer once on `load`.
  - It applies data with `setData` (new search or re-score only), and selection and hover
    with `setPaintProperty` on constant values, `setFeatureState` and `moveLayer`. These
    update in place within a frame and never remove or re-add a layer.

**Fixed layer set:**

| Layer | Contents |
|---|---|
| `heat` (custom) | heatmap |
| `route-{A,B,C}-base` | neutral route lines |
| `route-{A,B,C}-risk` | risk-coloured segments from checkpoint stretches; opacity 0 unless selected |
| `cp-{A,B,C}` | symbol layer with an SDF icon per level: shape + colour, "?" for UNKNOWN |
| `route-labels` | symbol layer with `text-allow-overlap: false` |
| truck | DOM marker |

### 5.3 Component tree

```
App
├─ AppShell (responsive: side panel ≥1280 · overlay 768–1279 · bottom sheet <768)
│  ├─ Panel
│  │  ├─ TripForm
│  │  │  ├─ PlaceCombobox ×2 (+ SwapButton)
│  │  │  ├─ DepartureField (date + time + zone label + "Now")
│  │  │  ├─ LoadWeightField
│  │  │  ├─ IntervalSegmented
│  │  │  └─ SubmitButton (disabled reason)
│  │  ├─ SearchProgress (stage label, slow notice)
│  │  ├─ Banners (stale, partial data, fewer routes, recorded scenario, offline)
│  │  └─ Results
│  │     ├─ Verdict (recommended / least risk / withheld, No Travel warning)
│  │     ├─ RouteCardList → RouteCard (RiskBar, badges)
│  │     ├─ Explanation
│  │     └─ RouteDetail → RiskStrip, CheckpointTable
│  ├─ MapArea (lazy chunk)
│  │  ├─ MapView (container + MapController)
│  │  ├─ CheckpointPopover
│  │  ├─ HeatTooltip
│  │  ├─ Legend
│  │  └─ NoWebGLNotice
│  └─ TimelineBar
│     ├─ ForecastSlider (arrival tick, ">48 h" end marker)
│     ├─ PlayButton
│     ├─ TimeLabel
│     ├─ HeatVariableSelect
│     └─ HeatToggle
└─ LiveRegion (single polite announcer + assertive for No Travel)
```

- Data hooks live in `src/api/` (`useRoutes`, `useAssessment`, `useHeatmap`,
  `usePlaces`). Components stay presentational.
- The mobile bottom sheet uses CSS scroll-snap: the peek shows the verdict, with no
  gesture library.

### 5.4 Design tokens

- `src/design/tokens.ts` is the single source, typed with `as const`. It defines colour
  (neutrals, accent, risk scale ×6 including UNKNOWN), space, radius, font sizes, shadow,
  z-index, durations and easings.
- A 20-line Vite plugin serves `virtual:tokens.css` (`:root { --risk-severe: … }`) from
  the same object. Components use only `var(--…)`. MapLibre paints, the palette texture and
  the SDF icon colours import `tokens.ts` directly.
- The rule.md §9 grep passes because hex values exist only in `tokens.ts`.
- **Risk palette:** sequential in hue and in lightness from Low to No Travel, with no
  red/green pair. OKLCH lightness drops at least 12 points Low → Moderate → High, then at
  least 6 for each of the last two steps (High → Severe, Severe → No Travel): below that
  there is no room for 12-point steps that keep chroma of at least 0.11. It is checked in
  CI by a Vitest test, `tokens.a11y.test.ts`:
  - contrast ≥ 3:1 against the basemap and panel backgrounds;
  - adjacent levels still separate under simulated protan, deutan and tritan vision
    (Brettel/Viénot matrices, ΔE threshold).

  No Travel also gets a pattern and icon. UNKNOWN is a neutral hatch with "?". Every risk
  display pairs colour with the No Travel hatch/icon and a text label.
- Typography: one variable sans (Inter, self-hosted, subset, `font-display: swap`) with
  `font-variant-numeric: tabular-nums`, and at most 4 sizes in the panel.

### 5.5 Accessibility

- React Aria provides keyboard support and ARIA for the combobox, slider and segmented
  control. All focus styles come from a `--focus-ring` token.
- Inputs have visible `<label>`s. Errors are linked with `aria-describedby` and announced
  through `LiveRegion`.
- The map canvas is `aria-hidden`. Its content is fully available in the panel (verdict,
  cards, `CheckpointTable` as a real `<table>`) to satisfy the FR-22 AC.
- Reduced motion: camera `fitBounds({duration: 0})`, no cross-fade, no card transitions.
- Touch targets ≥ 44 px; layout checked at 360 px and at 200% zoom.

### 5.6 Bundle budget (rule.md §10: initial ≤ 250 KB gzip, excluding the map chunk)

| Initial chunk | Est. gzip |
|---|---|
| react + react-dom 19 | ≈ 60 KB |
| react-aria-components (ComboBox, Slider, DateField, TimeField, ToggleButtonGroup, Switch) | ≈ 70 KB |
| @internationalized/date | ≈ 15 KB |
| @tanstack/react-query | ≈ 13 KB |
| zod v4 | ≈ 15 KB |
| zustand | ≈ 1 KB |
| app code + CSS | ≈ 35 KB |
| **Total** | **≈ 210 KB** |

| Lazy chunks | Est. gzip |
|---|---|
| maplibre-gl + MapArea + layer code | ≈ 250 KB |
| heatmap worker | ≈ 5 KB |

- A `scripts/check-bundle.mjs` step reads `dist/.vite/manifest.json`, gzips each chunk
  reachable from the entry without crossing a dynamic import, and fails CI above 250 KB.
- The map chunk is preloaded with `<link rel="modulepreload">` after first paint, so the
  map appears quickly without counting against the budget.
- Self-hosted fonts, and no images except SDF icons drawn to a canvas at runtime. That
  keeps Lighthouse Performance ≥ 90 on desktop.

---

## 6. Testing strategy

| Layer | Tooling | What |
|---|---|---|
| Domain | `pytest`, `hypothesis`, `coverage` (branch, `fail_under=100` for `truckwx/domain`) | Every rule.md §7 boundary as a parametrized test. Load-rule edges. Partial-data rule. Sampler properties (attribution sum = L, marks, 612 mi → 26). ETA monotonic and end = arrival. Hour alignment (14:20 → 14:00–15:00 slot; +3 h shifts slots). Summary fixture 50/100/450 → 0.58. One recommender fixture per tie-breaker. Withheld, low-confidence and all-no-travel. Explanation snapshot per deciding key plus the coverage sentence present or absent. Purity grep. |
| Clients | `pytest` + `respx` (httpx mock); JSON fixtures in `tests/clients/fixtures/` | Request params, unit assertions, timeout → one retry → typed error, 429 + `Retry-After`, malformed payloads. Open-Meteo fixtures are recorded real responses (CC BY). **TomTom fixtures are small hand-built responses in TomTom's schema**, because the terms forbid storing real results in a public repo. |
| Services | pytest with fake clients | Dedupe, cache hit/miss, quota guard priorities, via-point fallback, distinctness filter, deadline → 504, partial weather → UNKNOWN |
| API | `pytest-django` + DRF `APIClient` | Every endpoint: success, each validation error, each FR-24 row's error shape and status, throttling, payload limits |
| Frontend unit | Vitest + Testing Library + MSW | Hooks (loading, empty, error, success), form validation (weight parsing, DST gap, zone switch), stale logic, schema rejection, formatters, token palette checks, `cum_s` interpolation, lattice index math, base64 decoders |
| E2E (QA) | Playwright (Chromium, WebKit, Firefox) with `page.route` serving recorded API fixtures | Main flow, every PRD §4.2 state S1–S11, keyboard-only run, 360 px viewport, axe-core scan per state. CI runs the Chromium project. |
| Performance (QA) | `npm run perf:slider`: Playwright on headed Chrome with the GPU, against `vite preview` + fixtures | Injects a `PerformanceObserver({type: 'longtask'})`, drags the slider 0→48→0 and plays it, pans and zooms. Fails on any long task over 50 ms. Records a Chrome trace (`tracing.start`) as an artifact. Run on the reference laptop, because CI's software GL is not representative. |
| Lighthouse | `@lhci/cli` desktop preset against `vite preview` | Asserts Performance ≥ 90 and Accessibility ≥ 95 in CI |

No test touches the network or the real clock: `freezegun` for the backend, and Vitest
fake timers plus an injected clock for the frontend.

---

## 7. Deployment, environments, CI

### 7.1 Hosting decision

**Vercel Hobby (free, no card): one project, same origin.** Production:
`https://truckwx.vercel.app` (the `weather-aware-truck-routing.vercel.app` name belongs to
another account).
- `vercel.json` at the repo root:
  - Build: `npm ci --prefix frontend`, then `npm run build --prefix frontend`. The output,
    `frontend/dist`, is served from Vercel's CDN.
  - Function: `api/index.py` puts `backend/` on `sys.path` and exposes `config.wsgi` as
    `app`. Dependencies come from `api/requirements.txt`, a pinned export of
    `backend/uv.lock`; CI fails if it drifts. `tzdata` is a direct dependency, so
    `zoneinfo` never relies on the image's zone files.
  - Python 3.12 is pinned in `api/.python-version`. The builder reads the pin next to the
    entry point, not at the repo root (a root pin was uploaded and ignored), and the CLI
    builder ignores a pin whose version is not installed, so CI installs 3.12 first.
    Checked once on a temporary preview function: Python 3.12.16, and US zones load from
    the `tzdata` package with the system zone files hidden.
  - `excludeFiles` keeps the frontend, tests and docs out of the function. Its payload,
    including the installed packages that `vercel build` keeps in `.vercel/python` and maps
    in, is 196.0 MB uncompressed (8,137 files) against the 500 MB Python limit. CI measures
    it on every push.
  - `maxDuration: 60` s: above the 25 s search deadline (NFR-P6) plus a cold start. The
    Hobby ceiling with Fluid compute (on for this project) is 300 s.
  - `routes` (Vercel's routing phases; `rewrites` and `headers` cannot tell a file hit
    from a miss): `/api` and `/api/*` → the function; then the filesystem; a missing
    `/assets/*` file → a plain 404; any other path → `/index.html` (SPA fallback). In the
    `hit` phase only, `/assets/*` get `public, max-age=31536000, immutable`, so a 404 is
    never cached for a year. Everything else keeps Vercel's `max-age=0, must-revalidate`,
    so a deploy is picked up. Vercel serves brotli or gzip by `Accept-Encoding`.
- Function limits that shape the backend: read-only filesystem with a writable `/tmp`
  (500 MB, per instance, not persistent); in-process caches and counters are per instance
  (§2.4); default region `iad1` (Washington, D.C.).
- Deployment Protection stays at the project default: preview and per-deployment URLs need
  a Vercel login, while the production domain is public (checked: production answers 200,
  a preview URL redirects to the login).
- `DJANGO_ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS` hold the production host for Production,
  and `.vercel.app` / `https://*.vercel.app` (with a separate secret key, no API keys) for
  Preview.
- The root `Dockerfile` stays: it builds the same app as one container (gunicorn +
  WhiteNoise, `--bind 0.0.0.0:$PORT`) for local runs or any container host. It is not
  deployed.
- Hobby is for personal, non-commercial use, which covers this take-home.

**Why Vercel:**
- Free with no card, and the CLI deploys with a token from this machine and from CI.
- NFR-R6: an idle Vercel function cold-starts a small Python bundle instead of waking a
  sleeping container. The measured first response after idle is in the README.

**Alternatives considered** (updated 2026-12-06):

| Option | Why not chosen |
|---|---|
| Railway Hobby | The original choice. The trial expired, and a paid plan ($5/mo) is required. |
| Hugging Face Docker Space | Creating the Space returned 402: Docker and Gradio Spaces on free cpu-basic now require a PRO subscription. Only static Spaces are free. |
| Render free | Sleeps after 15 min; wakes in about a minute. Fails NFR-R6. |
| Railway Free plan | Sleeps after 5–10 min. |
| Fly.io | Needs a card, and `flyctl` is not installed. |
| Render Starter | $7/mo. |

**Local machine, as checked:**

| Tool | Status |
|---|---|
| Python | 3.14.4 default; **3.12.10 available through `py -3.12` and uv** |
| uv | 0.12.15 |
| Node | 24.15.0 |
| npm / pnpm | 11.12.1 / 11.1.3 |
| git | 2.53 |
| Docker | 29.4. Not needed to deploy: Vercel builds from source. |
| gh | Logged in as 786raees |
| vercel | 58.4 CLI installed; the repo and CI run `npx vercel@68.6.0` with `--token` (never `vercel login`, which waits for a browser) |
| fly, render, netlify | Not installed |

The project pins Python 3.12 through `requires-python = ">=3.12,<3.13"` in
`pyproject.toml`; CI uses `uv python install 3.12`. `.python-version` is git-ignored
except `api/.python-version`, which pins the Vercel function (§7.1). Node 22 LTS is pinned
through `engines` and `.nvmrc`.

### 7.2 Environment variables

`backend/.env.example`:
```
DJANGO_SECRET_KEY=change-me                 # required in prod; app refuses to start without it
DJANGO_DEBUG=false                          # default false
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1    # comma list; prod: truckwx.vercel.app
CSRF_TRUSTED_ORIGINS=                        # prod: https://truckwx.vercel.app
CORS_ALLOWED_ORIGINS=                        # empty when same-origin (default deploy)
TOMTOM_API_KEY=your-tomtom-key              # routing (secret, backend only)
GEOAPIFY_API_KEY=your-geoapify-key          # autocomplete (secret, backend only)
OPEN_METEO_API_KEY=                          # optional; empty = free non-commercial endpoint
TOMTOM_BASE_URL=https://api.tomtom.com      # TomTom API base URL; override only for a proxy or tests
GEOAPIFY_BASE_URL=https://api.geoapify.com  # Geoapify API base URL; override only for a proxy or tests
OPEN_METEO_BASE_URL=https://api.open-meteo.com  # Open-Meteo API base URL; override only for a proxy or tests
LOG_LEVEL=INFO                              # root log level: DEBUG, INFO, WARNING or ERROR
```
`frontend/.env.example`:
```
VITE_API_BASE_URL=/api/v1                   # same-origin default; full URL if split
VITE_MAP_STYLE_URL=https://tiles.openfreemap.org/styles/positron   # public; no key
```
- No secret is ever a `VITE_*` variable.
- The CARTO fallback (`https://basemaps.cartocdn.com/gl/positron-gl-style/style.json`,
  which now takes a key) is only a style-URL change. If it is ever used, its public,
  domain-restricted key goes in `VITE_MAP_STYLE_URL`.

### 7.3 CI (`.github/workflows/ci.yml`, on push and pull_request)

**Job `backend`** (ubuntu, `astral-sh/setup-uv`, Python 3.12):
```
uv sync --frozen
uv run ruff format --check --config pyproject.toml . ../api
uv run ruff check --config pyproject.toml . ../api
uv run mypy truckwx/domain
uv run pytest --cov
uv run pytest -m perf
```
Branch coverage is enforced at 100% on `truckwx/domain`. Timing-budget tests carry the
`perf` marker, are left out of the default run and run in their own step.

**Job `frontend`** (Node 22, `npm ci`):
```
tsc --noEmit
eslint --max-warnings 0 .
prettier --check .
vitest run --coverage
vite build
node scripts/check-bundle.mjs
```

**Job `e2e`** (needs `frontend`):
```
npx playwright install --with-deps chromium
playwright test --project=chromium
lhci autorun
```
Reports are uploaded as artifacts.

**Job `rules`:** the rule.md §2 log grep, the §5 secret grep, the §9 token grep and the
§15 threshold grep, so the rules check is automated as well.

The `backend` job also lints `api/` and fails if `api/requirements.txt` differs from a
fresh `uv export` of the lock.

**Job `deploy`** (every push; `needs` backend, frontend, e2e and rules):
```
setup-python from api/.python-version, setup-uv
vercel pull --yes --environment=production
vercel build --prod                     # log kept for the next check
check: build log says Python 3.12, .vc-config runtime is python3.12,
       payload (function folder + mapped packages) < 500 MB
vercel deploy --prebuilt --prod         # main only
node frontend/scripts/smoke-deploy.mjs https://truckwx.vercel.app   # main only
```
Branches get the build checks before merge; only `main` deploys. Vercel's Git integration
is not connected, so a red `main` never deploys and every deploy is smoke-checked. Repo
secrets: `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID`. On a Hobby team Vercel only
deploys commits whose author is the owner's linked GitHub login (Account Settings →
Authentication → Login Connections). The manual fallback is `vercel deploy --prod` from a
clean checkout (remote build).

### 7.4 What the user must do

1. **TomTom:** create a free account at developer.tomtom.com (no card). Create one API key
   with the Routing API enabled and add it as a Vercel Production env var, `TOMTOM_API_KEY`.
2. **Geoapify:** create a free account at myprojects.geoapify.com (no card) and put the
   key in Vercel as `GEOAPIFY_API_KEY`. The required "Powered by Geoapify" and
   © OpenStreetMap attribution is rendered in the panel footnotes.
3. **Vercel:** a Hobby account (free, no card) and a token for CI (repo secret
   `VERCEL_TOKEN`). Link the GitHub account `786raees` under Account Settings →
   Authentication → Login Connections, or Vercel blocks CI deploys of its commits
   (`TEAM_ACCESS_REQUIRED`).
4. **Optional:** an Open-Meteo Standard key (€29/mo) if review-day traffic or shared
   egress IPs cause 429s (§9 C-1, risk R1).
5. **No keys needed for:** Open-Meteo (free tier), OpenFreeMap, timezonefinder.

---

## 8. Key decisions (ADR log)

**ADR-01 TomTom for routing**
- *Context:* FR-06 needs 3 routes for 500–1,500 mi US truck trips, per-point times (FR-07),
  road names, and a free tier.
- *Decision:* TomTom Calculate Route with `travelMode=truck` and `maxAlternatives=2`
  (alongside route A alone and two via-point calls, answered within a time budget: ADR-13).
  - 20k requests/month free, no card, 5 QPS.
  - Alternatives can be 0–5, and no distance limit is documented.
  - `progress` gives per-point travel time; `importantRoadStretch` gives road numbers.
- *Rejected:*
  - **OpenRouteService:** alternatives only up to 100 km.
  - **GraphHopper:** the free plan has no truck profile.
  - **Mapbox:** no truck profile.
  - **HERE:** truck use is 5k/month, and the Base plan excludes "Asset Management" (vehicle
    route calculation). A card may be needed.
  - **OSRM demo:** no SLA, no truck profile.

**ADR-02 Geoapify for autocomplete**
- *Context:* FR-01 needs type-ahead. TomTom's typeahead search is only 2.5k/month (Suggest
  is 10k/month but returns no coordinates) and cannot be cached server-side. Nominatim
  forbids autocomplete. Photon has no SLA.
- *Decision:* Geoapify autocomplete: 3,000/day, no card, cache allowed, attribution
  required. This costs a second key, which buys roughly 30× the monthly quota.
- *Rejected:*
  - **Mapbox:** temporary results may only be used with a Mapbox map, and may not be cached.
  - **HERE:** licence risk, as in ADR-01.
  - **LocationIQ:** the free plan's autocomplete is unclear.

**ADR-03 Open-Meteo for weather**
- *Context:* Needs hourly wind, gusts, liquid rain and snowfall rates for 7+ days at
  hundreds of points.
- *Decision:* Open-Meteo, which has:
  - multi-point POST;
  - native mph and inch units (snowfall in inches when `precipitation_unit=inch`);
  - preceding-hour sums for precipitation;
  - 16-day horizon (8 used);
  - a US blend of HRRR, then GFS;
  - CC BY 4.0, with caching allowed.

  The free tier is non-commercial. A public portfolio/assessment demo with no ads or
  subscriptions fits the stated examples, but this is our reading, recorded in the README.
- *Rejected:*
  - **NWS:** no hourly precipitation rate.
  - **Tomorrow.io:** small free quota.
  - **Self-hosted GFS/NBM GRIB pipeline:** best quota story, but too much risk and build
    time for the grade.

**ADR-04 Browser-held route set, no routing cache**
- *Context:* TomTom terms §11.4 forbid server-side caching that serves several users.
  FR-04 and FR-12 require re-scoring without routing calls.
- *Decision:* `/assessments` and `/heatmap` take the route set in the body.
- *Rejected:* a server cache keyed by O/D (violates the terms); a server session store
  (same issue, plus state).

**ADR-05 Fixed 80,000 lb truck profile** (see §9 C-3). Routes do not depend on load, so a
load change only re-scores.

**ADR-06 Custom WebGL2 heatmap layer** (§4.4).
- *Rejected:* deck.gl (bundle size and per-tick layer descriptors), the built-in `heatmap`
  layer (wrong semantics), and GeoJSON cells (re-layout on each tick).

**ADR-07 0.5° global lattice for the heatmap**
- *Context:* Open-Meteo bills per location.
- *Decision:* A fixed global lattice gives shared cache keys and about 260 nodes per
  1,000 mi trip.
- *Rejected:* 0.25° (4× the cost); a route-aligned grid (no reuse between searches).
- *Amended (STORY-10 review, 2026-12-07):* a 503 that made the browser wait out the minute
  is replaced by a quota-adaptive step (0.5°, 1.0°, 2.0°; at most 400 nodes) and, past
  2.0°, a partial `200` whose nearest nodes are filled first (§4.1). The heatmap holds back
  the calls its own search's checkpoints still need, so it can no longer make them UNKNOWN.
- *Amended (STORY-10 review round 2):* the held-back count is taken at each reservation,
  under the quota lock, not once at planning, so requests sent at once no longer count
  checkpoint calls twice; nodes go out nearest first and a chunk is cut to the room left;
  a point in flight is shared, not fetched twice; the hour and day windows are checked at
  the chosen step, and every wait is capped at an hour.

**ADR-08 Conservative slot weather** (§2.2 `forecast.py`). Wind is the max of the instants
at the slot's two ends. Precipitation is the preceding-hour sum stamped at the slot end. A
safety tool should not under-read inside the hour the truck is driving.

**ADR-09 Single process + LocMemCache**
- *Decision:* One gunicorn process with 8 threads makes the cache, quota counters and
  Open-Meteo concurrency semaphore exact, with no extra infrastructure.
- *Rejected:* Redis/Upstash (another account and network hop); FileBasedCache (slower,
  culling quirks).
- *Deploy note:* on Vercel the "single process" is one function instance, so the cache and
  counters are exact per instance only (§2.4).

**ADR-10 Same-origin deploy on Vercel Hobby** (§7.1)
- *Decision:* One Vercel project: the SPA as static output and Django as one Python
  function behind `/api/`. No CORS, free with no card, one account.
- *Rejected:* Railway (trial expired, paid plan required); Hugging Face Docker Space (PRO
  required, 402 on create); Render free (sleeps, about a minute to wake).
- *Cost:* in-process caches, quota counters and throttles are per function instance
  (§2.4).

**ADR-11 React Aria + Zustand + TanStack Query + CSS Modules/tokens**
- *Decision:* Accessible primitives without visual opinions; render-isolated map state;
  cancellation and keyed caching; one token source.
- *Rejected:* Redux (weight), Tailwind (it encourages magic values outside the token
  grep, and the map needs JS tokens anyway), MUI (bundle size and visual defaults).

**ADR-12 FR-25 storm scenario as a synthetic Open-Meteo source**
- *Context:* FR-25 needs reproducible bad weather. Recorded TomTom routes cannot be
  committed.
- *Decision:* `scenarios/winter_storm.json` defines a moving storm: a track of centres per
  hour, a radius, and peak wind, rain and snow profiles. `clients/scenario.py` answers
  Open-Meteo-shaped requests for any point and hour relative to departure. Routing stays
  live on a fixed trip (Denver, CO → Chicago, IL). Everything downstream is the unchanged
  live pipeline.

**ADR-13 Routes within a time budget**
- *Context:* NFR-P3 asks for route lines in p50 ≤ 3 s. TomTom's time to compute a
  700–1,000 mi truck route with two alternatives varied from 2.3 s to 6.6 s on
  2026-12-06; one route alone takes about 1.1 s, and one through a via-point 1–2.5 s.
  Waiting for the alternatives (the first design, with both via-point calls started
  alongside) gave a server-time median of 4.1–5.2 s over the five reference trips.
- *Measured both ways (2026-12-06, five reference trips plus Brownsville → Laredo,
  El Paso → San Diego and Detroit → Buffalo, from a laptop outside the US):*
  - Alternatives, waited for: median 5.18 s; 3 routes on 7 of 8 trips; the retry pair on
    2 of 8; B and C on average 22% slower than A.
  - No alternatives, via-points only (12% offset): median 5.42 s, because the retry
    round was needed on 6 of 8 trips; fewer than 3 routes on 5 of 8. A sweep of the
    first-try offset from 6% to 25% on all eight trips found no value that settles most
    trips: corridors like Seattle → Salt Lake City (I-84) have no distinct via route
    within 1.5x, and at Detroit → Buffalo the midpoint lies in Ontario.
  - Time budget (this decision): medians 2.88 s and 2.80 s, then 2.72 s in-process and
    2.75–2.77 s through a local server once each worker prepared its own routes (samples
    and simplified line) while the request waited. Alternatives answered the border trips
    (TomTom was quick there); the five reference trips were answered at the budget with
    route A and the via routes back (1–3 routes; 3 routes on 3 of 8 trips in the last
    run); no retry. A via route arriving within about 0.1 s of the budget is not prepared
    in time and is dropped.
- *Decision:* start four calls at once: route A alone, route A with two alternatives, and
  a via-point each side at 20% of the distance (clamped 40–200 mi; 20% gave the most
  usable via routes in the sweep). Answer from the alternatives if they are back within
  `ROUTES_BUDGET_S` = 2.7 s, topped up from via routes when short; otherwise answer at the
  budget with route A plus the distinct via routes back. Drop late answers; never wait
  for them or prepare them. One retry fits the 5-request cap and runs only if it can be
  back in time.
- *Grace (added before review, product ruling):* a 1-route answer defeats the feature
  (comparing routes by weather risk). With fewer than 2 distinct routes at the budget,
  wait for the calls in flight until there are 2, the alternatives answer, or
  `ROUTES_GRACE_CAP_S` = 4.5 s. The p50 target is unchanged; the worst case is bounded
  by the cap. Measured on the eight trips: median 2.71 s (2.77 s over the five reference
  trips), p90 3.31 s, max 4.51 s; one trip (Seattle → Salt Lake City) used the grace and
  reached the cap with route A only, its via routes back in the grace being duplicates
  or over 1.5x and the alternatives arriving at 4.6 s. In the run before, it got
  TomTom's 3 alternatives at 3.98 s and Detroit → Buffalo got them at 3.18 s.
- *Hard cap, honest notices and the request cap (review round 3):* the cap now ends every
  search, including one where route A itself is late: the via routes back are the answer,
  or with none a 504 routing timeout at about 4.5 s. "Only N distinct routes exist" is
  said only when every call answered; otherwise the notice is `fewer_routes_in_time`
  ("Showing the N routes found in time; more may exist."). The 5-call cap is now 5 HTTP
  requests: only route A may use the client's retry, on the one spare request. Ferries
  are avoided and checked. Live on the eight trips (2026-12-06, in-process, laptop
  outside the US): median 2.74 s over the five reference trips and over all eight, max
  3.98 s (Seattle → Salt Lake City, 3 routes); 3 routes on 5 of 8; Dallas → Denver and
  Denver → Chicago answered at the budget with 2 and `fewer_routes_in_time`; El Paso →
  San Diego with 2 and `fewer_routes` (every call answered, at 1.90 s).
- *Trade-off:* TomTom's own alternatives are the better routes, but they are given up
  whenever TomTom takes longer than the budget and 2 or more routes are back; the answer
  then has fewer routes more often, with a notice that says they were the ones found in
  time. Latency is bounded instead of following TomTom's: 2.7 s plus processing
  normally, 4.5 s at worst.
- *Cost:* 4 TomTom calls per search instead of 3. TomTom's free tier is 20,000 Routing
  requests a month (about 666 a day) at 5 requests a second (pricing and QPS pages,
  checked 2026-12-06): about 166 searches a day at 4 calls, below NFR-R5's former 200
  (amended in the PRD), and about 133 when the spare request is used. One search stays
  within 5 QPS; two searches in the same second can get a 429, which route A's call
  retries once on the spare request when `Retry-After` ≤ 2 s. A paid TomTom plan raises
  the quota without code changes: only `TOMTOM_API_KEY` changes.
- *Rejected:* waiting for TomTom's alternatives (latency follows TomTom: 2.3–6.6 s);
  via-points only with no alternatives call (both slower and worse, above).

---

## 9. Conflicts with rules and PRD, and the amendments assumed

| ID | Conflict | Assumed amendment (owner: PM/orchestrator) |
|---|---|---|
| C-1 | **NFR-R5** wants ≥ 200 cold searches/day on free tiers. Open-Meteo bills each location as a call (10k/day, 600/min per IP), and one cold reference search needs about 384. | Change to: "≥ 25 fully cold reference searches/day on the free tier; warm or overlapping searches cost 0; an optional `OPEN_METEO_API_KEY` lifts the limits." Routing (TomTom, 20,000/month) allows about 166 searches/day at 4 calls each, traded for the NFR-P3 latency bound (ADR-13; NFR-R5 amended to ≥ 160 for routing); geocoding (Geoapify, 3,000/day) meets ≥ 200. |
| C-2 | **rule.md §8 / NFR-R2** say external responses are cached, with routing at 6 h. TomTom terms §11.4 forbid shared caching of results. | `docs(rules)` amendment: "Routing results are not cached server-side (provider terms); the browser holds the route set for re-scoring." As a result, NFR-P4's warm-cache p95 ≤ 1.5 s applies to `/assessments` + `/heatmap`. A full warm search is bounded by the 2.7 s routing budget plus processing (ADR-13). |
| C-3 | **A-18** says to use the truck profile with the load weight, but FR-04/05/12 say a load change must not re-route. | Route with a fixed 80,000 lb gross truck profile, so routes are valid for any accepted cargo. Load affects risk only. The README records this. |
| C-4 | **rule.md §4** layout has no top-level `Dockerfile`, `.github/` or `scripts/`. | The README "Decisions" entry adds `Dockerfile` (container image), `api/` + `vercel.json` (Vercel deploy), `.github/` (CI) and `ARCHITECTURE.md`. `scripts/` lives inside `frontend/`. |

---

## 10. Risks and mitigations

| # | Risk | Likelihood / impact | Mitigation |
|---|---|---|---|
| R1 | **Open-Meteo 429s on review day.** Per-IP limits are shared with other tenants on Vercel's shared egress IPs; a few cold searches can use up the minute. | Medium / high: UNKNOWN checkpoints, heatmap paused | Quota guard with checkpoint priority; 0.5° lattice; shared cache keys; warm the reference trips before review (a script calls them); FR-25 scenario needs no quota; optional paid key is a config switch. |
| R2 | **TomTom quota, terms or alternative quality.** Alternatives may be under 3 or near-identical for some O/D pairs. Licence wording around "Evaluation Use". | Medium / medium | Via-point fallback with distinctness filter (FR-06); honest "only N"; 5 QPS guard; attribution per §17.3; README states the terms reading. HERE is the documented fallback client (same interface). |
| R3 | **Custom WebGL heatmap complexity.** Shader bugs, or MapLibre custom-layer API differences between majors. | Medium / high (40% of the grade is UI smoothness) | Build it early (story 8) behind a small interface (`setData`, `setHour`, `setVariable`, `setVisible`); pin the MapLibre version; unit-test the CPU-side lattice math; deck.gl `SolidPolygonLayer` is the documented fallback behind the same interface. |
| R4 | OpenFreeMap has no SLA. | Low / medium | The style URL is env-configurable; CARTO Positron fallback; the map shows a "basemap unavailable" notice while routes and heatmap still render on a blank background. |
| R5 | Recommendation edge case: a route that is mostly UNKNOWN can rank first because UNKNOWN is excluded (A-16). | Low / medium | Low-confidence badge above 10%; coverage sentence always shown (FR-14); `avg_risk=None` sorts last. Flagged for the PM. |
| R6 | **Cold start after idle on Vercel**, or production put behind Deployment Protection by mistake. | Low / medium | A 47 MB function payload (Django and a few packages); first response after ≥ 20 min idle measured and recorded in the README; every deploy is smoke-checked against the public production URL; a warm-up script before review (STORY-20). |

---

## 11. Suggested implementation order (input to the PM's stories)

1. **SETUP: scaffolding, tooling, CI.**
   - `backend/`: uv, Django project, `truckwx` packages, ruff/mypy/pytest config,
     `/api/v1/health`.
   - `frontend/`: Vite React TS strict, ESLint/Prettier/Vitest, tokens module and plugin
     stub.
   - `.env.example` files, root `Dockerfile`, GitHub Actions (all four jobs), README
     skeleton with the env table.
2. **Deploy skeleton** to Vercel, with health and the SPA shell live and auto-deploy on
   green `main`. This proves NFR-R6 early.
3. **Domain: risk.** Thresholds, enum, classifier, load rules, partial-data rule, all
   boundary tests.
4. **Domain: route math.** Geometry, sampler and attribution, ETA, hour alignment, property
   tests.
5. **Domain: decision.** Summary, recommender states, explanation templates and snapshots.
6. **Clients and services: weather.** Open-Meteo client, cache, batching, semaphore, quota
   guard, scenario client.
7. **Clients and services: routing and places.** TomTom client, via-point fallback,
   distinctness, labels; Geoapify + timezonefinder; `/places`, `/routes`, `/assessments`,
   error handler, throttles, deadline.
8. **Heatmap backend + WebGL layer spike.** `/heatmap` (corridor, lattice, encoding) and
   the custom layer rendering a fixture at 60 fps. This de-risks R3 before UI polish.
9. **Frontend shell.** Tokens, layout across three breakpoints, panel, empty state, live
   region, lazy map with basemap.
10. **Trip form.** Comboboxes, departure with timezone/DST, load, interval, validation,
    stale logic.
11. **Map results.** Route layers, selection and hover, checkpoints with SDF icons,
    popover, labels, fit-to-routes.
12. **Results panel.** Verdict, cards, risk bar, explanation, risk strip, checkpoint table,
    every state banner (S3–S11).
13. **Slider and heatmap integration.** Timeline bar, truck marker, play, variable and
    toggle, legend, hover tooltip, cross-fade.
14. **Hardening.** Perf trace script, Lighthouse CI, axe e2e for every state, 360 px pass,
    error-row e2e (FR-24).
15. **FR-25 recorded storm scenario** (only after every Must is done).
16. **README completion**, warm-up script, walkthrough prep.

---

## 12. Sources (verified 2026-12-05)

**Routing / geocoding**
- TomTom
  - [Calculate Route](https://docs.tomtom.com/routing-api/documentation/tomtom-maps/calculate-route)
  - [Guidance instructions](https://docs.tomtom.com/routing-api/documentation/tomtom-maps/guidance-instructions)
  - [Pricing](https://docs.tomtom.com/pricing)
  - [QPS limits](https://docs.tomtom.com/platform/documentation/api-best-practices/qps-limits)
  - [Terms](https://docs.tomtom.com/legal/terms-and-conditions)
  - [Fuzzy search](https://docs.tomtom.com/search-api/documentation/search-service/fuzzy-search)
  - [Places Suggest](https://docs.tomtom.com/places-search-api/documentation/places-search/suggest)
- HERE
  - [Pricing](https://www.here.com/get-started/pricing)
  - [Base plan restrictions](https://www.here.com/get-started/pricing/base-plan-restrictions)
  - [Alternatives](https://docs.here.com/routing/docs/routing-v8-get-alternative-routes.md)
- Mapbox
  - [Directions](https://docs.mapbox.com/api/navigation/directions/)
  - [Pricing](https://www.mapbox.com/pricing)
  - [Geocoding](https://docs.mapbox.com/api/search/geocoding/)
- GraphHopper
  - [Pricing](https://www.graphhopper.com/pricing/)
  - [Profiles](https://docs.graphhopper.com/openapi/map-data-and-routing-profiles/openstreetmap/standard-routing-profiles)
- OpenRouteService: [Hosted API restrictions](https://giscience.github.io/openrouteservice/hosted-api-restrictions), [Plans](https://account.heigit.org/info/plans)
- Geoapify: [Pricing](https://www.geoapify.com/pricing/), [Terms](https://www.geoapify.com/terms-and-conditions/)
- LocationIQ: [Pricing](https://locationiq.com/pricing)
- Photon: [photon.komoot.io](https://photon.komoot.io/)

**Weather**
- Open-Meteo
  - [Forecast docs](https://open-meteo.com/en/docs)
  - [Terms](https://open-meteo.com/en/terms)
  - [Pricing](https://open-meteo.com/en/pricing)
  - [Licence](https://open-meteo.com/en/licence)
  - [Rate limiting](https://github.com/open-meteo/open-meteo/blob/main/docs/api-rate-limiting.md)
  - [GFS](https://open-meteo.com/en/docs/gfs-api)
- Also verified by test calls: POST support, `hourly_units` of `mph` and `inch`, and the
  `X-RateLimit-Cost` header.

**Hosting**
- Railway: [Pricing](https://railway.com/pricing) (rejected: trial expired)
- Hugging Face: [Spaces overview](https://huggingface.co/docs/hub/spaces-overview) (rejected: Docker Spaces need PRO, 402 on create, 2026-12-06)
- Render: [Free tier](https://render.com/docs/free)
- Fly.io: [Pricing](https://docs.fly.io/about/pricing)
- Vercel (checked 2026-12-06): [Python runtime](https://vercel.com/docs/functions/runtimes/python), [Duration](https://vercel.com/docs/functions/configuring-functions/duration), [Limits](https://vercel.com/docs/functions/limitations), [Request headers](https://vercel.com/docs/headers/request-headers), [Hobby collaboration](https://vercel.com/docs/deployments/troubleshoot-project-collaboration), [Hobby](https://vercel.com/docs/plans/hobby)

**Basemap**
- OpenFreeMap: [Home](https://openfreemap.org), [Quick start](https://openfreemap.org/quick_start/)
- CARTO: [Basemap terms](https://carto.com/legal/basemap-terms/)
- MapTiler: [Pricing](https://www.maptiler.com/cloud/pricing/)
- Stadia: [Pricing](https://stadiamaps.com/pricing/)

**Libraries**
- [timezonefinder (PyPI)](https://pypi.org/project/timezonefinder/), 9.2.0
- [tzfpy (PyPI)](https://pypi.org/project/tzfpy/)
