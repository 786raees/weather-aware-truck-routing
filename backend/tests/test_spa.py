from pathlib import Path

from django.test import Client
from pytest_django.fixtures import Settings


def test_unknown_path_serves_spa_index(client: Client, settings: Settings, tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<!doctype html><title>shell</title>")
    settings.FRONTEND_DIST = tmp_path

    for path in ("/", "/trip/abc"):
        response = client.get(path)
        assert response.status_code == 200
        assert b"<title>shell</title>" in response.content
        assert response["Cache-Control"] == "no-cache"


def test_missing_build_returns_404(client: Client, settings: Settings, tmp_path: Path) -> None:
    settings.FRONTEND_DIST = tmp_path

    assert client.get("/").status_code == 404


def test_api_paths_are_not_swallowed_by_spa(client: Client) -> None:
    assert client.get("/api/v1/nope").status_code == 404


def test_hashed_assets_are_immutable_and_others_revalidate(
    client: Client, settings: Settings, tmp_path: Path
) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-CD8gJ5ua.js").write_text("console.log(1)")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    settings.WHITENOISE_ROOT = tmp_path

    hashed = client.get("/assets/index-CD8gJ5ua.js")
    plain = client.get("/favicon.svg")

    assert hashed.status_code == 200
    assert "immutable" in hashed["Cache-Control"]
    assert plain.status_code == 200
    assert "immutable" not in plain["Cache-Control"]


def test_index_html_file_is_not_cached(client: Client, settings: Settings, tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<!doctype html><title>shell</title>")
    settings.WHITENOISE_ROOT = tmp_path

    response = client.get("/index.html")

    assert response.status_code == 200
    assert response["Cache-Control"] == "no-cache"
