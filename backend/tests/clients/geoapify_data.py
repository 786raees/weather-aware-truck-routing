"""Recorded Geoapify responses (see fixtures/geoapify/README.md)."""

import json
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures" / "geoapify"
AUTOCOMPLETE_URL = "https://api.geoapify.com/v1/geocode/autocomplete"
KEY = "test-geoapify-key-never-shown"


def load(text: str) -> Any:  # noqa: ANN401 - raw JSON
    """The recorded response for the query `text` ("el paso" -> el_paso.json)."""
    return json.loads((FIXTURES / f"{text.replace(' ', '_')}.json").read_text(encoding="utf-8"))
