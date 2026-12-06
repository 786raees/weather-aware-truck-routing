import pytest
from django.test import Client
from pytest_django.fixtures import Settings

ERROR = {"error": {"code": "not_found", "message": "No API endpoint at this path."}}


@pytest.mark.parametrize("debug", [False, True])
@pytest.mark.parametrize("path", ["/api/v1/does-not-exist-api", "/api/v2/health", "/api/", "/api"])
def test_unknown_api_path_returns_json_error(
    client: Client, settings: Settings, path: str, debug: bool
) -> None:
    settings.DEBUG = debug

    response = client.get(path)

    assert response.status_code == 404
    assert response["Content-Type"] == "application/json"
    assert response.json() == ERROR


def test_unknown_api_path_post_is_not_blocked_by_csrf() -> None:
    response = Client(enforce_csrf_checks=True).post("/api/v1/nope", {})

    assert response.status_code == 404
    assert response.json() == ERROR


def test_path_that_only_starts_with_api_is_not_an_api_path(client: Client) -> None:
    response = client.get("/apiary")

    assert response["Content-Type"] != "application/json"
