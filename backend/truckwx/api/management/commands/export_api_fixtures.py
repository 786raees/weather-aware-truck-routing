"""Write the frontend's API fixtures from the real pipeline (`--check` compares instead).

It also writes `frontend/src/api/limits.json`, the input limits the API validates against
(load bounds, intervals, departure window, same-place distance), so the trip form checks
the same numbers without re-typing them (rule.md §7).

Each scenario in `tests/api/scenarios.py` runs `/routes`, then `/assessments` and
`/heatmap`, through the real views, services and clients, with TomTom and Open-Meteo
answered at the httpx transport from hand-built routes and edited recorded forecasts, and
the clock and the quota's minute window frozen. The frontend tests read the responses from
`frontend/src/test/fixtures/api/<name>.json`, so they always match what the backend sends.
`/places` fixtures (`places/<query>.json`) come from the recorded Geoapify responses through
the real view and service. A development tool: it needs the dev dependencies (respx) and is
run with the test settings:

    DJANGO_SETTINGS_MODULE=tests.settings uv run python manage.py export_api_fixtures [--check]
"""

import json
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any, Final
from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.test import Client, override_settings

FRONTEND_SRC: Final = Path(settings.BASE_DIR).parent / "frontend" / "src"
OUT_DIR: Final = FRONTEND_SRC / "test" / "fixtures" / "api"
LIMITS_PATH: Final = FRONTEND_SRC / "api" / "limits.json"
# Recorded Geoapify queries the trip-form tests type (tests/clients/fixtures/geoapify).
PLACE_QUERIES: Final = ("dall", "dallas", "denver", "chicago")
UPSTREAMS: Final = {
    "TOMTOM_API_KEY": "fixture-key",
    "TOMTOM_BASE_URL": "https://api.tomtom.com",
    "OPEN_METEO_API_KEY": "",
    "OPEN_METEO_BASE_URL": "https://api.open-meteo.com",
}


class _QuotaClock:
    """`time` for the quota guard: one fixed instant, so the minute window a fixture is made
    in (and the lattice step the heatmap's room allows) cannot change it."""

    def __init__(self, now: float) -> None:
        self.now = now

    def time(self) -> float:
        return self.now


def _post(client: Client, path: str, data: dict[str, Any]) -> Any:  # noqa: ANN401 - JSON
    response = client.post(path, data, content_type="application/json")
    if response.status_code != 200:
        raise CommandError(f"{path} answered {response.status_code}: {response.content[:300]!r}")
    return response.json()


def _json(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"


def render_places(text: str) -> str:
    """`GET /api/v1/places?q=<text>` answered from the recorded Geoapify response."""
    import respx  # a dev dependency, like the test helpers

    from tests.clients.geoapify_data import AUTOCOMPLETE_URL, respond

    cache.clear()
    with (
        override_settings(
            GEOAPIFY_API_KEY="fixture-key", GEOAPIFY_BASE_URL="https://api.geoapify.com"
        ),
        respx.mock(assert_all_called=True) as router,
    ):
        router.get(AUTOCOMPLETE_URL).mock(side_effect=respond)
        response = Client(HTTP_HOST="localhost").get("/api/v1/places", {"q": text})
    if response.status_code != 200:
        raise CommandError(f"/places?q={text} answered {response.status_code}")
    return _json(response.json())


def render_limits() -> str:
    """The input limits the API validates against, for the trip form."""
    from truckwx.api import serializers
    from truckwx.domain import thresholds

    q = serializers.PlacesQuery().fields["q"]
    return _json(
        {
            "load_min_lb": thresholds.LOAD_MIN_LB,
            "load_max_lb": thresholds.LOAD_MAX_LB,
            "intervals_mi": list(thresholds.CHECKPOINT_INTERVALS_MI),
            "default_interval_mi": thresholds.DEFAULT_INTERVAL_MI,
            "same_place_mi": serializers.SAME_PLACE_MI,
            "departure_earliest_s": int(serializers.DEPARTURE_EARLIEST.total_seconds()),
            "departure_latest_s": int(serializers.DEPARTURE_LATEST.total_seconds()),
            "place_query_min_chars": q.min_length,
            "place_query_max_chars": q.max_length,
        }
    )


def outputs(out: Path, limits: Path) -> dict[Path, Callable[[], str]]:
    """Every file the command writes, with the function that renders it."""
    from tests.api.scenarios import SCENARIOS

    files: dict[Path, Callable[[], str]] = {
        out / f"{name}.json": partial(render, name) for name in SCENARIOS
    }
    for text in PLACE_QUERIES:
        files[out / "places" / f"{text}.json"] = partial(render_places, text)
    files[limits] = render_limits
    return files


def render(name: str) -> str:
    """The fixture file for one scenario, as written."""
    # Test helpers and respx are dev dependencies: imported only when the command runs.
    from tests.api.scenarios import NOW, SCENARIOS, mocked_upstreams
    from tests.conftest import JoiningExecutor
    from truckwx.services import quota, routes

    scenario = SCENARIOS[name]
    cache.clear()  # weather, quota and throttle state: each scenario starts cold
    clock = _QuotaClock(NOW.timestamp())
    with (
        mock.patch.object(quota, "time", clock),
        override_settings(**UPSTREAMS),
        mock.patch("django.utils.timezone.now", return_value=NOW),
        # /routes leaves late via-point calls running; they must finish inside the mocks.
        mock.patch.object(routes, "ThreadPoolExecutor", JoiningExecutor),
        mocked_upstreams(scenario),
    ):
        client = Client(HTTP_HOST="localhost")
        found = _post(client, "/api/v1/routes", scenario.routes_request())
        routes_set = found["routes"]
        assessed = _post(client, "/api/v1/assessments", scenario.assessments_request(routes_set))
        heatmap = _post(client, "/api/v1/heatmap", scenario.heatmap_request(routes_set))
    return _json({"routes": found, "assessments": assessed, "heatmap": heatmap})


class Command(BaseCommand):
    help = "Write (or with --check, compare) frontend/src/test/fixtures/api/*.json."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--check", action="store_true", help="fail if a committed fixture is out of date"
        )
        parser.add_argument("--out", type=Path, default=OUT_DIR, help="fixture directory")
        parser.add_argument("--limits", type=Path, default=LIMITS_PATH, help="form limits file")

    def handle(self, *args: Any, check: bool, out: Path, limits: Path, **options: Any) -> None:  # noqa: ANN401
        files = outputs(out, limits)
        stale = []
        for path, render_file in files.items():
            text = render_file()
            if check:
                if not path.is_file() or path.read_text(encoding="utf-8") != text:
                    stale.append(path.name)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            self.stdout.write(f"wrote {path.name} ({len(text) // 1024} KB)")
        if stale:
            raise CommandError(
                f"Out of date: {', '.join(stale)}. Run export_api_fixtures and commit the result."
            )
        if check:
            self.stdout.write(f"{len(files)} fixtures match the pipeline.")
