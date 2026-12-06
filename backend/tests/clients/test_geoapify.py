import logging

import httpx
import pytest
import respx
from pytest_django.fixtures import Settings

from tests.clients.geoapify_data import AUTOCOMPLETE_URL, DALLAS_ID, KEY, load
from truckwx.clients import geoapify
from truckwx.clients.errors import UpstreamBadResponse, UpstreamTimeout, UpstreamUnavailable
from truckwx.clients.geoapify import Place
from truckwx.services.deadline import Deadline


@pytest.fixture(autouse=True)
def _key(settings: Settings) -> None:
    settings.GEOAPIFY_API_KEY = KEY
    settings.GEOAPIFY_BASE_URL = "https://api.geoapify.com"


def search(text: str) -> list[Place]:
    return geoapify.autocomplete(text, Deadline(25, clock=lambda: 0.0))


def recorded(respx_mock: respx.MockRouter, text: str) -> respx.Route:
    return respx_mock.get(AUTOCOMPLETE_URL).respond(200, json=load(text))


def test_request_asks_for_five_lower_48_results(respx_mock: respx.MockRouter) -> None:
    route = recorded(respx_mock, "dall")

    search("dall")

    assert route.call_count == 1
    assert dict(route.calls.last.request.url.params) == {
        "text": "dall",
        "filter": "countrycode:us|rect:-124.85,24.4,-66.88,49.39",
        "limit": "5",
        "format": "json",
        "apiKey": KEY,
    }


def test_recorded_dall_answer_becomes_places(respx_mock: respx.MockRouter) -> None:
    recorded(respx_mock, "dall")

    places = search("dall")

    assert len(places) == 5
    assert places[0] == Place(
        id=DALLAS_ID,
        label="Dallas, TX, USA",
        name="Dallas",
        region="TX",
        lat=32.7762719,
        lon=-96.7968559,
    )
    assert [p.label for p in places[1:]] == [
        "Dallas, OR, USA",
        "Dallas, GA, USA",
        "Dallastown, PA, USA",
        "Dallas, NC, USA",
    ]


def test_us_places_outside_the_lower_48_are_dropped(respx_mock: respx.MockRouter) -> None:
    recorded(respx_mock, "honolulu")  # three Hawaii results

    assert search("honolulu") == []


def test_places_in_other_countries_are_dropped(respx_mock: respx.MockRouter) -> None:
    recorded(respx_mock, "toronto")  # Toronto, ON lies inside the lower-48 rectangle

    assert [p.label for p in search("toronto")] == ["Toronto, IA, USA", "Toronto, KS, USA"]


def test_a_place_without_a_name_uses_its_first_address_line(
    respx_mock: respx.MockRouter,
) -> None:
    body = load("dall")
    del body["results"][0]["name"]
    body["results"][0]["address_line1"] = "100 Main St"
    respx_mock.get(AUTOCOMPLETE_URL).respond(200, json=body)

    assert search("dall")[0].name == "100 Main St"


def test_no_more_than_five_places_even_if_more_come_back(respx_mock: respx.MockRouter) -> None:
    body = load("dall")
    body["results"] *= 2
    respx_mock.get(AUTOCOMPLETE_URL).respond(200, json=body)

    assert len(search("dall")) == 5


@pytest.mark.parametrize(
    ("query", "labels"),
    [
        # `formatted` led with the township: "South Chicago Township, Chicago, IL".
        ("chicago", ["Chicago, IL, USA", "Chicago Heights, IL, USA", "Chicago Ridge, IL, USA"]),
        # `formatted` named the enclosing town: "Boston, New Boston, TX".
        ("boston tx", ["Boston, TX, USA", "New Boston, TX, USA", "New Boston, TX, USA"]),
        # `formatted` hid the place's own name: "San Diego, CA".
        ("tijuana", ["Tijuana River Valley, CA, USA", "Tijuana River Valley, CA, USA"]),
        # A suburb's `name` is its parent city ("New York" for Brooklyn).
        ("brooklyn", ["Brooklyn, NY, USA"]),
        # Addresses keep the street and the city.
        ("1600 pennsylvania", ["1600 Pennsylvania Avenue, Palm Harbor, FL, USA"]),
    ],
)
def test_labels_name_the_place_itself(
    respx_mock: respx.MockRouter, query: str, labels: list[str]
) -> None:
    recorded(respx_mock, query)

    got = [p.label for p in search(query)]

    assert got[: len(labels)] == labels


def test_a_suburb_is_named_after_itself_not_its_city(respx_mock: respx.MockRouter) -> None:
    recorded(respx_mock, "brooklyn")

    first = search("brooklyn")[0]

    assert (first.name, first.label) == ("Brooklyn", "Brooklyn, NY, USA")


def test_a_chicago_suburb_keeps_its_own_name(respx_mock: respx.MockRouter) -> None:
    recorded(respx_mock, "chicago")  # result 4 is the suburb Chicago Lawn

    assert search("chicago")[3].label == "Chicago Lawn, IL, USA"


def test_a_point_of_interest_named_like_its_town_is_not_repeated(
    respx_mock: respx.MockRouter,
) -> None:
    recorded(respx_mock, "boston tx")  # amenity "Old Boston" in the town of Old Boston

    assert search("boston tx")[3].label == "Old Boston, TX, USA"


@pytest.mark.parametrize("query", ["new york", "texas"])
def test_whole_states_are_dropped(respx_mock: respx.MockRouter, query: str) -> None:
    body = load(query)
    assert [r["result_type"] for r in body["results"]] == ["state"]
    recorded(respx_mock, query)

    assert search(query) == []


def test_a_result_without_a_state_code_still_gets_a_clean_label(
    respx_mock: respx.MockRouter,
) -> None:
    body = load("dall")
    del body["results"][0]["state_code"]
    respx_mock.get(AUTOCOMPLETE_URL).respond(200, json=body)

    assert search("dall")[0].label == "Dallas, USA"


@pytest.mark.parametrize(
    "broken",
    [
        {"lat": 32.7, "lon": -96.8, "country_code": "us"},  # no place_id
        {"lat": "north", "lon": -96.8},
        {"lon": -96.8},
        None,
        "Dallas",
    ],
)
def test_one_malformed_result_is_skipped_and_logged(
    respx_mock: respx.MockRouter, caplog: pytest.LogCaptureFixture, broken: object
) -> None:
    body = load("dall")
    body["results"].insert(1, broken)
    respx_mock.get(AUTOCOMPLETE_URL).respond(200, json=body)

    with caplog.at_level(logging.WARNING, logger="truckwx.clients.geoapify"):
        places = search("dall")

    assert len(places) == 5
    assert places[0].label == "Dallas, TX, USA"
    assert "skipped malformed geoapify result 1" in caplog.text
    assert KEY not in caplog.text


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(401, json={"statusCode": 401, "error": "Unauthorized"}),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"features": []}),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"results": None}),
        httpx.Response(200, json={"results": {"0": {}}}),
    ],
)
def test_unexpected_answers_are_bad_responses(
    respx_mock: respx.MockRouter, response: httpx.Response
) -> None:
    respx_mock.get(AUTOCOMPLETE_URL).mock(return_value=response)

    with pytest.raises(UpstreamBadResponse) as info:
        search("dall")
    assert info.value.upstream == "geocoding"
    assert KEY not in str(info.value)


def test_server_errors_are_retried_once_then_unavailable(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(AUTOCOMPLETE_URL).respond(503)

    with pytest.raises(UpstreamUnavailable):
        search("dall")
    assert route.call_count == 2


def test_timeouts_are_typed(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(AUTOCOMPLETE_URL).mock(side_effect=httpx.ReadTimeout("slow"))

    with pytest.raises(UpstreamTimeout):
        search("dall")


def test_the_key_never_reaches_a_log_line_even_at_debug(
    respx_mock: respx.MockRouter, caplog: pytest.LogCaptureFixture
) -> None:
    respx_mock.get(AUTOCOMPLETE_URL).mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json=load("dall"))]
    )
    caplog.set_level(logging.DEBUG)

    search("dall")

    assert KEY not in caplog.text
