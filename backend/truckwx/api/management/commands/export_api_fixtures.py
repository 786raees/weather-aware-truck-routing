"""Write the frontend's API fixtures from the real pipeline (`--check` compares instead).

Each scenario in `tests/api/scenarios.py` runs `/routes`, then `/assessments` and
`/heatmap`, through the real views, services and clients, with TomTom and Open-Meteo
answered at the httpx transport from hand-built routes and edited recorded forecasts, and
the clock frozen. A heatmap the weather quota refuses (the long trip's checkpoints and
nodes do not fit one free-tier minute) is asked again after its `Retry-After`, as the
browser does, so every fixture holds the heatmap the user ends up seeing. The
frontend tests read the responses from `frontend/src/test/fixtures/api/<name>.json`, so
they always match what the backend sends. A development tool: it needs the dev
dependencies (respx) and is run with the test settings:

    DJANGO_SETTINGS_MODULE=tests.settings uv run python manage.py export_api_fixtures [--check]
"""

import json
from pathlib import Path
from typing import Any, Final
from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.test import Client, override_settings

OUT_DIR: Final = Path(settings.BASE_DIR).parent / "frontend" / "src" / "test" / "fixtures" / "api"
UPSTREAMS: Final = {
    "TOMTOM_API_KEY": "fixture-key",
    "TOMTOM_BASE_URL": "https://api.tomtom.com",
    "OPEN_METEO_API_KEY": "",
    "OPEN_METEO_BASE_URL": "https://api.open-meteo.com",
}


class _QuotaClock:
    """`time` for the quota guard: one fixed instant, moved on by hand, so the minute window
    a fixture is made in cannot change it."""

    def __init__(self, now: float) -> None:
        self.now = now

    def time(self) -> float:
        return self.now


def _post(client: Client, path: str, data: dict[str, Any], clock: _QuotaClock) -> Any:  # noqa: ANN401 - JSON
    response = client.post(path, data, content_type="application/json")
    if response.status_code == 503:  # quota: wait as asked, then the browser's one retry
        clock.now += response.json()["error"]["details"]["retry_after_s"]
        response = client.post(path, data, content_type="application/json")
    if response.status_code != 200:
        raise CommandError(f"{path} answered {response.status_code}: {response.content[:300]!r}")
    return response.json()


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
        found = _post(client, "/api/v1/routes", scenario.routes_request(), clock)
        routes_set = found["routes"]
        assessed = _post(
            client, "/api/v1/assessments", scenario.assessments_request(routes_set), clock
        )
        heatmap = _post(client, "/api/v1/heatmap", scenario.heatmap_request(routes_set), clock)
    fixture = {"routes": found, "assessments": assessed, "heatmap": heatmap}
    return json.dumps(fixture, ensure_ascii=False, separators=(",", ":")) + "\n"


class Command(BaseCommand):
    help = "Write (or with --check, compare) frontend/src/test/fixtures/api/*.json."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--check", action="store_true", help="fail if a committed fixture is out of date"
        )
        parser.add_argument("--out", type=Path, default=OUT_DIR, help="fixture directory")

    def handle(self, *args: Any, check: bool, out: Path, **options: Any) -> None:  # noqa: ANN401
        from tests.api.scenarios import SCENARIOS

        stale = []
        for name in SCENARIOS:
            path = out / f"{name}.json"
            text = render(name)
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
            self.stdout.write(f"{len(SCENARIOS)} fixtures match the pipeline.")
