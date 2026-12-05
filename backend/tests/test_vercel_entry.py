import runpy
from pathlib import Path

from django.core.handlers.wsgi import WSGIHandler

VERCEL_ENTRY = Path(__file__).resolve().parents[2] / "api" / "index.py"


def test_vercel_entry_exposes_the_django_wsgi_app() -> None:
    assert isinstance(runpy.run_path(str(VERCEL_ENTRY))["app"], WSGIHandler)
