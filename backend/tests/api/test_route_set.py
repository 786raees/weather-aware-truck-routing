"""The route-set validator `/assessments` and `/heatmap` use on the set `/routes` returned."""

import json
from typing import Any

import pytest
import respx
from django.test import Client
from pytest_django.fixtures import Settings

from tests.api.error_shape import assert_error
from tests.clients.tomtom_data import BASE_URL, EAST, FAST_S, KEY, STRAIGHT, URL_PATTERN, WEST
from tests.clients.tomtom_data import body as tomtom_body
from tests.clients.tomtom_data import route as tomtom_route
from truckwx.api.parsers import MAX_BODY_BYTES
from truckwx.api.serializers import RouteSetSerializer


def a_route(route_id: str = "A", vertices: int = 3) -> dict[str, Any]:
    return {
        "id": route_id,
        "roads": ["I-25 N"],
        "length_mi": 12.5,
        "duration_s": 6 * (vertices - 1),
        "coordinates": [[-104.98, 39.74 + i * 0.001] for i in range(vertices)],
        "cum_s": [6 * i for i in range(vertices)],
    }


def errors(routes: object) -> Any:  # noqa: ANN401 - DRF error detail
    serializer = RouteSetSerializer(data={"routes": routes})
    assert not serializer.is_valid()
    return serializer.errors["routes"]


def test_a_full_set_from_routes_is_valid(
    client: Client, respx_mock: respx.MockRouter, settings: Settings
) -> None:
    settings.TOMTOM_API_KEY, settings.TOMTOM_BASE_URL = KEY, BASE_URL
    respx_mock.get(url__regex=URL_PATTERN).respond(
        200,
        json=tomtom_body(
            tomtom_route(STRAIGHT, FAST_S),
            tomtom_route(EAST, FAST_S * 1.1),
            tomtom_route(WEST, FAST_S * 1.2),
        ),
    )
    trip = {"origin": {"lat": 33.0, "lon": -100.0}, "destination": {"lat": 40.2, "lon": -100.0}}
    returned = client.post("/api/v1/routes", trip, content_type="application/json").json()

    serializer = RouteSetSerializer(data={"routes": returned["routes"]})

    assert serializer.is_valid(), serializer.errors
    first = serializer.validated_data["routes"][0]
    assert first["coordinates"][0] == tuple(returned["routes"][0]["coordinates"][0])


def test_10000_vertices_are_accepted_and_10001_are_not() -> None:
    assert RouteSetSerializer(data={"routes": [a_route(vertices=10_000)]}).is_valid()

    assert "coordinates" in errors([a_route(vertices=10_001)])[0]


def test_at_most_three_routes_with_unique_ids() -> None:
    too_many = [a_route("A"), a_route("B"), a_route("C"), a_route("A")]
    assert errors(too_many) == {
        "non_field_errors": ["Ensure this field has no more than 3 elements."]
    }
    assert errors([]) == {"non_field_errors": ["Ensure this field has at least 1 elements."]}
    assert errors([a_route("A"), a_route("A")]) == ["Route ids must be unique."]
    assert "id" in errors([a_route("D")])[0]


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"cum_s": [0, 1200, 600]}, "cum_s"),  # goes back in time
        ({"cum_s": [5, 600, 1200]}, "cum_s"),  # does not start at the departure
        ({"cum_s": [0, 1200]}, "cum_s"),  # not parallel to the coordinates
        ({"cum_s": [0, 600, 1199.5], "duration_s": 1201}, "cum_s"),  # ends 1.5 s early
        ({"cum_s": [0, "600", 1200]}, "cum_s"),
        ({"cum_s": [0, True, 1200]}, "cum_s"),
        ({"cum_s": []}, "cum_s"),
        ({"cum_s": None}, "cum_s"),
        ({"coordinates": [[-104.98, 39.74]], "cum_s": [0]}, "coordinates"),  # one vertex
        ({"coordinates": [[-104.98, 39.74, 0], [-104.9, 39.7], [-104.8, 39.6]]}, "coordinates"),
        ({"coordinates": [[-104.98, 91.0], [-104.9, 39.7], [-104.8, 39.6]]}, "coordinates"),
        ({"coordinates": [[-181.0, 39.0], [-104.9, 39.7], [-104.8, 39.6]]}, "coordinates"),
        ({"coordinates": [["-104.9", 39.0], [-104.9, 39.7], [-104.8, 39.6]]}, "coordinates"),
        ({"coordinates": "not a list"}, "coordinates"),
        ({"length_mi": 0}, "length_mi"),
        ({"duration_s": -1}, "duration_s"),
        ({"roads": ["I-25 N", "US-287 N", "I-70 E"]}, "roads"),
    ],
)
def test_a_malformed_route_is_rejected_on_its_field(change: dict[str, Any], field: str) -> None:
    assert field in errors([{**a_route(), **change}])[0]


def test_a_second_within_the_duration_is_accepted() -> None:
    route = {**a_route(), "cum_s": [0, 600, 1199.0], "duration_s": 1200}

    assert RouteSetSerializer(data={"routes": [route]}).is_valid()


def test_non_finite_json_numbers_are_refused(client: Client) -> None:
    response = client.post(
        "/api/v1/routes",
        '{"origin": {"lat": NaN, "lon": -96.8}, "destination": {"lat": 39.7, "lon": -105}}',
        content_type="application/json",
    )

    assert_error(response, 400, "parse_error")


def test_a_body_over_2_mb_is_refused_before_it_is_parsed(client: Client) -> None:
    padding = " " * MAX_BODY_BYTES  # whitespace: valid JSON, so only the size can refuse it
    data = json.dumps({"origin": {"lat": 33.0, "lon": -100.0}}) + padding

    response = client.post("/api/v1/routes", data, content_type="application/json")

    error = assert_error(response, 413, "body_too_large")
    assert error["message"] == "The request body is larger than 2 MB."


def test_a_body_of_exactly_2_mb_is_parsed(client: Client) -> None:
    data = json.dumps({"origin": {"lat": 33.0, "lon": -100.0}})
    data += " " * (MAX_BODY_BYTES - len(data))

    response = client.post("/api/v1/routes", data, content_type="application/json")

    # Parsed and validated: the destination is missing, so it is a field error, not a 413.
    error = assert_error(response, 400, "invalid_input")
    assert set(error["details"]["fields"]) == {"destination"}
