import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
UPSTREAM_KEYS = {"TOMTOM_API_KEY", "GEOAPIFY_API_KEY", "OPEN_METEO_API_KEY"}


def run_python(code: str, **env: str) -> subprocess.CompletedProcess[str]:
    """Import settings in a fresh interpreter, since they are evaluated once per process."""
    base = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("DJANGO_") and k not in UPSTREAM_KEYS
    }
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND_DIR,
        env={**base, "DJANGO_SETTINGS_MODULE": "config.settings", **env},
        capture_output=True,
        text=True,
        check=False,
    )


def test_startup_fails_without_secret_key_when_debug_is_off() -> None:
    result = run_python("import django; django.setup()")

    assert result.returncode != 0
    assert "DJANGO_SECRET_KEY is not set" in result.stderr


def test_manage_check_deploy_fails_without_secret_key() -> None:
    result = subprocess.run(
        [sys.executable, "manage.py", "check", "--deploy"],
        cwd=BACKEND_DIR,
        env={k: v for k, v in os.environ.items() if not k.startswith("DJANGO_")},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "DJANGO_SECRET_KEY is not set" in result.stderr


def test_debug_defaults_to_false() -> None:
    result = run_python(
        "from django.conf import settings; print(settings.DEBUG)", DJANGO_SECRET_KEY="x"
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False"


def test_debug_mode_starts_without_secret_key() -> None:
    result = run_python(
        "from django.conf import settings; print(settings.DEBUG)", DJANGO_DEBUG="true"
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "True"


def test_startup_rejects_the_env_example_placeholder_secret() -> None:
    result = run_python("import django; django.setup()", DJANGO_SECRET_KEY="change-me")

    assert result.returncode != 0
    assert "placeholder" in result.stderr


def test_debug_mode_accepts_the_placeholder_secret() -> None:
    result = run_python(
        "from django.conf import settings; print(settings.SECRET_KEY)",
        DJANGO_DEBUG="true",
        DJANGO_SECRET_KEY="change-me",
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "change-me"


def test_startup_rejects_a_whitespace_only_secret() -> None:
    result = run_python("import django; django.setup()", DJANGO_SECRET_KEY="   ")

    assert result.returncode != 0
    assert "DJANGO_SECRET_KEY is not set" in result.stderr
