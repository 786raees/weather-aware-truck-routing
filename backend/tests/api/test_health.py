import json

import pytest
from django.test import Client
from pytest_django.fixtures import Settings

from tests.test_settings import run_python


def test_health_reports_status_version_and_upstreams(client: Client) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert isinstance(body["version"], str)
    assert set(body["upstreams"]) == {"routing", "geocoding", "weather"}


def test_health_reports_missing_keys(client: Client, settings: Settings) -> None:
    settings.TOMTOM_API_KEY = ""
    settings.GEOAPIFY_API_KEY = ""
    settings.OPEN_METEO_API_KEY = ""

    upstreams = client.get("/api/v1/health").json()["upstreams"]

    assert upstreams == {
        "routing": "missing",
        "geocoding": "missing",
        "weather": "configured_free",
    }


def test_health_reports_configured_keys(client: Client, settings: Settings) -> None:
    settings.TOMTOM_API_KEY = "tt"
    settings.GEOAPIFY_API_KEY = "ga"
    settings.OPEN_METEO_API_KEY = "om"

    upstreams = client.get("/api/v1/health").json()["upstreams"]

    assert upstreams == {
        "routing": "configured",
        "geocoding": "configured",
        "weather": "configured_paid",
    }


@pytest.mark.parametrize("method", ["post", "put", "delete"])
def test_health_rejects_writes(client: Client, method: str) -> None:
    assert getattr(client, method)("/api/v1/health").status_code == 405


def test_health_answers_head_without_body(client: Client) -> None:
    response = client.head("/api/v1/health")

    assert response.status_code == 200
    assert response.content == b""


HEALTH_FROM_ENV = (
    "import django; django.setup(); from django.test import Client; "
    "print(Client().get('/api/v1/health').content.decode())"
)


def test_health_reads_missing_keys_from_a_clean_environment() -> None:
    result = run_python(HEALTH_FROM_ENV, DJANGO_SECRET_KEY="x", DJANGO_ALLOWED_HOSTS="testserver")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["upstreams"] == {
        "routing": "missing",
        "geocoding": "missing",
        "weather": "configured_free",
    }


def test_health_reads_configured_keys_from_the_environment() -> None:
    result = run_python(
        HEALTH_FROM_ENV,
        DJANGO_SECRET_KEY="x",
        DJANGO_ALLOWED_HOSTS="testserver",
        TOMTOM_API_KEY="tt",
        GEOAPIFY_API_KEY="ga",
        OPEN_METEO_API_KEY="om",
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["upstreams"] == {
        "routing": "configured",
        "geocoding": "configured",
        "weather": "configured_paid",
    }
