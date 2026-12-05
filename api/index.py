"""Vercel Python function: Django's WSGI app answers every `/api/` path (see vercel.json)."""

import sys
from pathlib import Path

# The Django project lives in backend/, the same layout as a local checkout.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from config.wsgi import application as app

__all__ = ["app"]
