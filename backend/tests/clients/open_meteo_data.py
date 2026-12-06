"""Recorded Open-Meteo responses (see fixtures/open_meteo/README.md) and a fake endpoint."""

import copy
import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx

FIXTURES = Path(__file__).parent / "fixtures" / "open_meteo"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


def load(name: str) -> Any:  # noqa: ANN401 - raw JSON
    return json.loads((FIXTURES / name).read_text())


RECORDED = load("three_points.json")  # Dallas, Denver, Chicago


DEEPLY_NESTED = "[" * 100_000 + "]" * 100_000  # json.loads raises RecursionError


def locations(n: int) -> list[dict[str, Any]]:
    """`n` recorded locations (cycling through the three), each a fresh copy to mutate."""
    return [copy.deepcopy(RECORDED[i % len(RECORDED)]) for i in range(n)]


def form(request: httpx.Request) -> dict[str, str]:
    return {key: values[0] for key, values in parse_qs(request.content.decode()).items()}


def point_count(request: httpx.Request) -> int:
    return len(form(request)["latitude"].split(","))


def respond(request: httpx.Request) -> httpx.Response:
    """Answer like Open-Meteo: a list for several points, a bare object for one."""
    n = point_count(request)
    return httpx.Response(200, json=locations(n) if n > 1 else locations(1)[0])
