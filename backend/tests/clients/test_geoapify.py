import logging

import httpx
import pytest
import respx
from pytest_django.fixtures import Settings

from tests.clients.geoapify_data import AUTOCOMPLETE_URL, DALLAS_ID, KEY, load, respond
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


def test_request_asks_for_eight_us_candidates(respx_mock: respx.MockRouter) -> None:
    route = recorded(respx_mock, "dall")

    search("dall")

    assert route.call_count == 1
    assert dict(route.calls.last.request.url.params) == {
        "text": "dall",
        "filter": "countrycode:us",  # the lower-48 box is checked here: upstream it is slow
        "limit": "8",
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
    recorded(respx_mock, "kaneohe")  # one Hawaii result

    assert search("kaneohe") == []


def test_lower_48_places_are_picked_out_of_the_candidates(respx_mock: respx.MockRouter) -> None:
    recorded(respx_mock, "honolulu")  # four Hawaii results and Honolulu, North Carolina

    assert [p.label for p in search("honolulu")] == ["Honolulu, NC, USA"]


def test_alaska_is_dropped_and_the_rest_kept(respx_mock: respx.MockRouter) -> None:
    recorded(respx_mock, "anchorage")

    assert [p.label for p in search("anchorage")] == ["Anchorage, KY, USA"]


def test_eight_candidates_give_at_most_five_distinct_places(
    respx_mock: respx.MockRouter,
) -> None:
    recorded(respx_mock, "100 main st")  # 8 addresses, three of them in Jacksonville, FL

    labels = [p.label for p in search("100 main st")]

    assert labels == [
        "100 Main Street, Mayo, FL, USA",
        "100 Main Street, Seville, GA, USA",
        "100 Main Street, Morven, GA, USA",
        "100 Main Street, Jacksonville, FL 32233, USA",
        "100 Main Street, Colquitt County, GA, USA",
    ]


def test_no_second_call_when_the_state_left_room_for_five_places(
    respx_mock: respx.MockRouter,
) -> None:
    body = load("dall")
    body["results"].append(load("texas")["results"][0])  # the state of Texas as well
    route = respx_mock.get(AUTOCOMPLETE_URL).respond(200, json=body)

    assert len(search("dall")) == 5
    assert route.call_count == 1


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
        ("boston tx", ["Boston, TX, USA", "New Boston, Bowie County, TX, USA"]),
        # `formatted` hid the place's own name: "San Diego, CA".
        ("tijuana", ["Tijuana River Valley, CA, USA"]),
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


@pytest.mark.parametrize(
    ("query", "city", "county"),
    [
        ("dallas", "Dallas, TX, USA", "Dallas County, TX, USA"),
        ("boise", "Boise, ID, USA", "Boise County, ID, USA"),
    ],
)
def test_a_county_is_labelled_as_a_county_and_its_city_stays_short(
    respx_mock: respx.MockRouter, query: str, city: str, county: str
) -> None:
    recorded(respx_mock, query)  # the city, then the county Geoapify names alike

    places = search(query)

    assert [p.label for p in places[:2]] == [city, county]
    assert places[1].name == county.split(",")[0]


def test_a_county_without_an_address_line_is_named_from_its_name(
    respx_mock: respx.MockRouter,
) -> None:
    body = load("dallas")
    del body["results"][1]["address_line1"]
    respx_mock.get(AUTOCOMPLETE_URL).respond(200, json=body)

    assert search("dallas")[1].label == "Dallas County, TX, USA"


def test_a_district_with_its_own_name_keeps_it(respx_mock: respx.MockRouter) -> None:
    # "west virginia" is the state alone; the city call adds Detroit's West Virginia Park,
    # a suburb whose `suburb` field holds the wider "New Center".
    respx_mock.get(AUTOCOMPLETE_URL).mock(side_effect=respond)

    labels = [p.label for p in search("west virginia")]

    assert labels == ["West Virginia, MN, USA", "West Virginia Park, MI, USA"]


def test_one_place_listed_twice_is_offered_once(respx_mock: respx.MockRouter) -> None:
    recorded(respx_mock, "brooklyn")  # Brooklyn, OH and Brooklyn, CT each come back twice

    labels = [p.label for p in search("brooklyn")]

    assert labels == ["Brooklyn, NY, USA", "Brooklyn, OH, USA", "Brooklyn, CT, USA"]


def test_alike_results_that_stay_alike_are_kept_once(respx_mock: respx.MockRouter) -> None:
    recorded(respx_mock, "tijuana")  # a city and a suburb, same name, same county

    assert [p.label for p in search("tijuana")] == ["Tijuana River Valley, CA, USA"]


def test_same_named_points_of_interest_get_their_street(respx_mock: respx.MockRouter) -> None:
    recorded(respx_mock, "walmart dallas")

    assert [p.label for p in search("walmart dallas")] == [
        "Walmart, Campwood Lane, Dallas, TX, USA",
        "Walmart, North Cockrell Hill Road, Dallas, TX, USA",
        "Walmart Supercenter, Samuell Boulevard, Dallas, TX, USA",
        "Walmart Supercenter, Lyndon B Johnson Freeway, Dallas, TX, USA",
        "Walmart Supercenter, Retail Road, Dallas, TX, USA",
    ]


def test_same_addresses_in_one_city_get_their_postcode(respx_mock: respx.MockRouter) -> None:
    recorded(respx_mock, "1600 pennsylvania")

    labels = [p.label for p in search("1600 pennsylvania")]

    assert labels[:3] == [
        "1600 Pennsylvania Avenue, Palm Harbor, FL, USA",
        "1600 Pennsylvania Avenue, Winter Park, FL, USA",
        "1600 Pennsylvania Street, Orlando, FL, USA",
    ]
    assert labels[3:] == [
        "1600 Pennsylvania Avenue, Altamonte Springs, FL 32701, USA",
        "1600 Pennsylvania Avenue, Altamonte Springs, FL 32730, USA",
    ]


def test_same_named_towns_in_one_state_get_their_county(respx_mock: respx.MockRouter) -> None:
    body = load("dall")
    twin = {**body["results"][0], "place_id": "twin", "lat": 33.5, "county": "Lamar County"}
    body["results"].insert(1, twin)
    respx_mock.get(AUTOCOMPLETE_URL).respond(200, json=body)

    labels = [p.label for p in search("dall")]

    assert labels[:3] == [
        "Dallas, Dallas County, TX, USA",
        "Dallas, Lamar County, TX, USA",
        "Dallas, OR, USA",
    ]


def test_a_point_of_interest_named_like_its_town_is_not_repeated(
    respx_mock: respx.MockRouter,
) -> None:
    recorded(respx_mock, "boston tx")  # amenity "Old Boston" in the town of Old Boston

    assert search("boston tx")[3].label == "Old Boston, TX, USA"


@pytest.mark.parametrize(
    ("query", "first"),
    [
        ("new york", ["New York, NY, USA", "Village of New York Mills, NY, USA"]),
        ("washington", ["Washington, DC, USA", "Washington Township, NJ, USA"]),
        ("nevada", ["Nevada City, CA, USA", "Nevada, MO, USA"]),
        ("texas", ["Texas City, TX, USA", "Town of Texas, WI, USA"]),
    ],
)
def test_a_state_name_finds_the_places_so_named(
    respx_mock: respx.MockRouter, query: str, first: list[str]
) -> None:
    assert [r["result_type"] for r in load(query)["results"]] == ["state"]  # the state alone
    route = respx_mock.get(AUTOCOMPLETE_URL).mock(side_effect=respond)

    places = search(query)

    assert [p.label for p in places[:2]] == first
    assert len(places) == 5
    assert [call.request.url.params.get("type") for call in route.calls] == [None, "city"]


def test_a_state_with_no_city_so_named_gives_no_places(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(AUTOCOMPLETE_URL).mock(side_effect=respond)

    assert search("new mexico") == []  # the city call offered only "New, KY"
    assert route.call_count == 2


@pytest.mark.parametrize(
    ("query", "first"),
    [
        ("new mex", "Puebla Mex, New York, NY, USA"),  # the state, then 7 points of interest
        ("north caro", "North Carolina Avenue, Albany, GA, USA"),
        ("west virg", "West Virginia Avenue, Houston, TX, USA"),
    ],
)
def test_a_partly_typed_state_name_lists_what_matches_in_at_most_two_calls(
    respx_mock: respx.MockRouter, query: str, first: str
) -> None:
    route = respx_mock.get(AUTOCOMPLETE_URL).mock(side_effect=respond)

    places = search(query)

    assert places[0].label == first
    assert len(places) == 5
    assert route.call_count <= 2


def test_without_a_state_in_the_answer_there_is_one_call(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(AUTOCOMPLETE_URL).mock(side_effect=respond)

    search("dall")

    assert route.call_count == 1


def test_a_failing_second_call_fails_the_search(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(AUTOCOMPLETE_URL).mock(
        side_effect=[httpx.Response(200, json=load("texas")), httpx.Response(401)]
    )

    with pytest.raises(UpstreamBadResponse):
        search("texas")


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
