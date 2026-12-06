"""Recorded Geoapify responses (see fixtures/geoapify/README.md)."""

import json
from pathlib import Path
from typing import Any

import httpx

FIXTURES = Path(__file__).parent / "fixtures" / "geoapify"
AUTOCOMPLETE_URL = "https://api.geoapify.com/v1/geocode/autocomplete"
KEY = "test-geoapify-key-never-shown"
DALLAS_ID = (  # place_id of Dallas, TX in dall.json
    "geoapify:51fa87e3afff3258c059e2a6abe05c634040f00101f9016d46640000000000c0020892030644616c6c6173"
)


def load(text: str) -> Any:  # noqa: ANN401 - raw JSON
    """The recorded response for the query `text` ("el paso" -> el_paso.json)."""
    return json.loads((FIXTURES / f"{text.replace(' ', '_')}.json").read_text(encoding="utf-8"))


def respond(request: httpx.Request) -> httpx.Response:
    """Answer like Geoapify from the recordings: `type=city` reads `<text>__city.json`."""
    params = request.url.params
    kind = params.get("type")
    return httpx.Response(200, json=load(params["text"] + (f"__{kind}" if kind else "")))
