import hashlib
import time
from collections.abc import Iterator

import httpx
import pytest
import respx
from pytest_django.fixtures import Settings

from tests.clients.geoapify_data import AUTOCOMPLETE_URL, DALLAS_ID, KEY, load
from truckwx.clients.errors import UpstreamTimeout, UpstreamUnavailable
from truckwx.services import places
from truckwx.services.deadline import PLACES_DEADLINE_S, Deadline


@pytest.fixture(autouse=True)
def _key(settings: Settings) -> None:
    settings.GEOAPIFY_API_KEY = KEY
    settings.GEOAPIFY_BASE_URL = "https://api.geoapify.com"


def search(query: str) -> list[dict[str, object]]:
    return places.search(query, Deadline(25, clock=lambda: 0.0))


def recorded(respx_mock: respx.MockRouter, text: str) -> respx.Route:
    return respx_mock.get(AUTOCOMPLETE_URL).respond(200, json=load(text))


@pytest.mark.parametrize(
    ("query", "normalised"),
    [("dall", "dall"), ("  Dall ", "dall"), ("EL\tPaso", "el paso"), ("el   paso", "el paso")],
)
def test_normalise_ignores_case_and_extra_whitespace(query: str, normalised: str) -> None:
    assert places.normalise(query) == normalised


def test_cache_key_is_a_hash_of_the_normalised_query() -> None:
    assert places.cache_key(" Dall ") == places.cache_key("dall")
    assert places.cache_key("dall") == f"geo:v1:{hashlib.sha1(b'dall').hexdigest()}"


def test_results_carry_the_place_and_its_timezone(respx_mock: respx.MockRouter) -> None:
    recorded(respx_mock, "dall")

    results = search("dall")

    assert len(results) == 5
    assert results[0] == {
        "id": DALLAS_ID,
        "label": "Dallas, TX, USA",
        "name": "Dallas",
        "region": "TX",
        "lat": 32.7762719,
        "lon": -96.7968559,
        "timezone": "America/Chicago",
    }
    assert [r["timezone"] for r in results] == [
        "America/Chicago",  # Dallas, TX
        "America/Los_Angeles",  # Dallas, OR
        "America/New_York",  # Dallas, GA
        "America/New_York",  # Dallastown, PA
        "America/New_York",  # Dallas, NC
    ]


@pytest.mark.parametrize(
    ("query", "label", "timezone"),
    [
        ("denver", "Denver, CO, USA", "America/Denver"),
        ("phoenix", "Phoenix, AZ, USA", "America/Phoenix"),  # no DST
        ("el paso", "El Paso, TX, USA", "America/Denver"),  # Mountain, unlike most of Texas
        ("chicago", "Chicago, IL, USA", "America/Chicago"),
    ],
)
def test_timezone_of_each_reference_city(
    respx_mock: respx.MockRouter, query: str, label: str, timezone: str
) -> None:
    recorded(respx_mock, query)

    first = search(query)[0]

    assert (first["label"], first["timezone"]) == (label, timezone)


def test_the_upstream_gets_the_normalised_query(respx_mock: respx.MockRouter) -> None:
    route = recorded(respx_mock, "el paso")

    search("  El   PASO ")

    assert route.calls.last.request.url.params["text"] == "el paso"


def test_same_normalised_query_calls_upstream_once(respx_mock: respx.MockRouter) -> None:
    route = recorded(respx_mock, "dall")

    first = search(" Dall ")
    second = search("dall")

    assert route.call_count == 1
    assert first == second


def test_an_empty_answer_is_cached_too(respx_mock: respx.MockRouter) -> None:
    route = recorded(respx_mock, "kaneohe")

    assert search("kaneohe") == []
    assert search("kaneohe") == []
    assert route.call_count == 1


def test_failures_are_not_cached(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(AUTOCOMPLETE_URL)
    route.side_effect = [respx.MockResponse(503), respx.MockResponse(503)]
    with pytest.raises(UpstreamUnavailable):
        search("dall")

    route.side_effect = None
    route.return_value = respx.MockResponse(200, json=load("dall"))

    assert search("dall")[0]["label"] == "Dallas, TX, USA"


class NorthHasNoZone:
    def timezone_at(self, *, lng: float, lat: float) -> str | None:
        return None if lat > 40 else "America/Chicago"


def test_a_place_without_a_timezone_is_left_out(
    respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded(respx_mock, "dall")
    monkeypatch.setattr(places, "_finder", NorthHasNoZone())

    assert [r["region"] for r in search("dall")] == ["TX", "GA", "PA", "NC"]  # not OR


@pytest.mark.perf
def test_cached_query_is_answered_in_under_20_ms(respx_mock: respx.MockRouter) -> None:
    recorded(respx_mock, "dall")
    search("dall")

    start = time.perf_counter()
    search("dall")
    elapsed_ms = (time.perf_counter() - start) * 1000

    assert elapsed_ms < 20


class HungUpstream:
    """A Geoapify that never answers: each attempt uses up its whole timeout on a fake clock."""

    def __init__(self, phases: tuple[str, ...] = ("read",)) -> None:
        self.now = 0.0
        self.phases = phases

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.now += sum(request.extensions["timeout"][phase] for phase in self.phases)
        raise httpx.ReadTimeout("hung")


def test_a_hung_upstream_is_a_geocoding_timeout_inside_the_places_budget(
    respx_mock: respx.MockRouter,
) -> None:
    hung = HungUpstream()
    route = respx_mock.get(AUTOCOMPLETE_URL).mock(side_effect=hung)

    with pytest.raises(UpstreamTimeout) as info:
        places.search("dall", Deadline(PLACES_DEADLINE_S, clock=lambda: hung.now))

    assert info.value.upstream == "geocoding"
    assert route.call_count == 2  # the one retry still fits
    assert hung.now <= PLACES_DEADLINE_S


def test_a_slow_street_address_answer_still_arrives(respx_mock: respx.MockRouter) -> None:
    now = [0.0]

    def slow(request: httpx.Request) -> httpx.Response:
        now[0] += 7.6  # Geoapify's slowest measured answer, "1600 pennsylvania"
        return httpx.Response(200, json=load("1600 pennsylvania"))

    route = respx_mock.get(AUTOCOMPLETE_URL).mock(side_effect=slow)

    results = places.search("1600 pennsylvania", Deadline(PLACES_DEADLINE_S, clock=lambda: now[0]))

    assert results[0]["label"] == "1600 Pennsylvania Avenue, Palm Harbor, FL, USA"
    assert route.call_count == 1
    assert now[0] <= PLACES_DEADLINE_S


def test_a_spent_places_deadline_is_a_geocoding_timeout_too(
    respx_mock: respx.MockRouter,
) -> None:
    hung = HungUpstream(phases=("connect", "read"))  # slow to connect, then slow to answer
    respx_mock.get(AUTOCOMPLETE_URL).mock(side_effect=hung)

    with pytest.raises(UpstreamTimeout) as info:
        places.search("dall", Deadline(PLACES_DEADLINE_S, clock=lambda: hung.now))

    assert info.value.upstream == "geocoding"


class Drip(httpx.SyncByteStream):
    """A body that sends one byte every 3 s on a fake clock; each read alone is quick."""

    def __init__(self, now: list[float]) -> None:
        self.now = now

    def __iter__(self) -> Iterator[bytes]:
        for _ in range(200):
            self.now[0] += 3.0
            yield b" "


def test_a_dripping_upstream_is_a_geocoding_timeout(respx_mock: respx.MockRouter) -> None:
    now = [0.0]
    respx_mock.get(AUTOCOMPLETE_URL).mock(
        side_effect=lambda request: httpx.Response(200, stream=Drip(now))
    )

    with pytest.raises(UpstreamTimeout):
        places.search("dall", Deadline(PLACES_DEADLINE_S, clock=lambda: now[0]))
    assert now[0] <= PLACES_DEADLINE_S + 3  # within one chunk of the places budget
