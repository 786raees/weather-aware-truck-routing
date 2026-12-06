import logging

import pytest
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.test import Client
from rest_framework import exceptions
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory

from tests.api.error_shape import assert_error
from truckwx.api.errors import SamePlace
from truckwx.clients.errors import (
    NoRouteFound,
    UpstreamBadResponse,
    UpstreamRateLimited,
    UpstreamTimeout,
    UpstreamUnavailable,
)
from truckwx.services.deadline import SearchDeadlineExceeded


def raising(exc: Exception) -> Response:
    """Call a DRF view that raises `exc` and return its rendered response."""

    @api_view(["GET"])
    def view(request: Request) -> Response:
        raise exc

    response: Response = view(APIRequestFactory().get("/x"))
    return response.render()


@pytest.mark.parametrize(
    ("exc", "status", "code", "details"),
    [
        (UpstreamTimeout("geocoding"), 504, "upstream_timeout", {"upstream": "geocoding"}),
        (UpstreamUnavailable("routing"), 502, "upstream_unavailable", {"upstream": "routing"}),
        (UpstreamBadResponse("weather"), 502, "upstream_unavailable", {"upstream": "weather"}),
        (NoRouteFound("routing"), 422, "no_route", None),
        (SearchDeadlineExceeded(), 504, "search_deadline_exceeded", None),
        (SamePlace(), 400, "same_place", None),
        (Http404(), 404, "not_found", None),
        (PermissionDenied(), 403, "permission_denied", None),
        (exceptions.ParseError(), 400, "parse_error", None),
        (exceptions.APIException("Nope.", code="custom_code"), 500, "custom_code", None),
    ],
)
def test_each_error_row_has_its_status_code_and_details(
    exc: Exception, status: int, code: str, details: dict[str, str] | None
) -> None:
    error = assert_error(raising(exc), status, code)
    assert error.get("details") == details


@pytest.mark.parametrize(("asked", "wait"), [(30, 30), (3600, 3600), (99999999999999999999, 3600)])
def test_upstream_rate_limit_passes_its_wait_on_up_to_an_hour(asked: int, wait: int) -> None:
    response = raising(UpstreamRateLimited("geocoding", asked))

    error = assert_error(response, 503, "upstream_quota_exhausted")
    assert error["details"] == {"upstream": "geocoding", "retry_after_s": wait}
    assert response["Retry-After"] == str(wait)


def test_upstream_rate_limit_without_a_wait_still_tells_the_client_when() -> None:
    response = raising(UpstreamRateLimited("geocoding", None))

    error = assert_error(response, 503, "upstream_quota_exhausted")
    assert error["details"]["retry_after_s"] == 60
    assert response["Retry-After"] == "60"


def test_validation_errors_are_listed_by_field() -> None:
    response = raising(exceptions.ValidationError({"q": ["Too short."]}))

    error = assert_error(response, 400, "invalid_input")
    assert error["details"] == {"fields": {"q": ["Too short."]}}


def test_validation_error_without_a_field_goes_under_non_field_errors() -> None:
    response = raising(exceptions.ValidationError("Bad."))

    error = assert_error(response, 400, "invalid_input")
    assert error["details"] == {"fields": {"non_field_errors": ["Bad."]}}


def test_throttled_rounds_the_wait_up() -> None:
    response = raising(exceptions.Throttled(wait=36.2))

    error = assert_error(response, 429, "rate_limited")
    assert error["details"] == {"retry_after_s": 37}
    assert response["Retry-After"] == "37"


def test_unexpected_exception_is_500_with_a_logged_request_id(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.ERROR, logger="truckwx.api.errors"):
        response = raising(RuntimeError("secret internals"))

    error = assert_error(response, 500, "internal_error")
    request_id = error["details"]["request_id"]
    assert len(request_id) == 32
    assert b"Traceback" not in response.content
    assert b"secret internals" not in response.content
    (record,) = caplog.records
    assert request_id in record.getMessage()
    assert record.exc_info is not None  # the stack trace goes to the log, not the client


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_wrong_method_on_a_real_endpoint_uses_the_error_shape(client: Client, method: str) -> None:
    response = getattr(client, method)("/api/v1/health")

    assert_error(response, 405, "method_not_allowed")
    assert "GET" in response["Allow"]


def test_upstream_failures_are_logged_without_a_stack_trace(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, logger="truckwx.api.errors"):
        raising(UpstreamUnavailable("geocoding", "geocoding answered 503"))

    (record,) = caplog.records
    assert record.levelno == logging.WARNING
    assert "geocoding answered 503" in record.getMessage()
    assert record.exc_info is None


@pytest.mark.parametrize("wait", [0, None])
def test_retry_after_is_never_below_one_second_for_our_throttle(wait: float | None) -> None:
    response = raising(exceptions.Throttled(wait=wait))

    error = assert_error(response, 429, "rate_limited")
    assert error["details"] == {"retry_after_s": 1}
    assert response["Retry-After"] == "1"


def test_retry_after_is_never_below_one_second_for_an_upstream_limit() -> None:
    response = raising(UpstreamRateLimited("geocoding", 0))

    error = assert_error(response, 503, "upstream_quota_exhausted")
    assert error["details"]["retry_after_s"] == 1
    assert response["Retry-After"] == "1"


@pytest.mark.parametrize(
    ("exc", "message"),
    [
        # PRD FR-24 (and FR-01 for place search): the words the user sees.
        (exceptions.Throttled(wait=37), "Too many searches. Try again in 37 s."),
        (UpstreamRateLimited("weather", 42), "Too many searches. Try again in 42 s."),
        (UpstreamUnavailable("geocoding"), "Place search is unavailable. Try again."),
        (UpstreamTimeout("geocoding"), "Place search is unavailable. Try again."),
        (UpstreamUnavailable("routing"), "Route service is unavailable. Try again."),
        (UpstreamTimeout("routing"), "Route service is unavailable. Try again."),
        (NoRouteFound("routing"), "No drivable route between these places."),
        (SamePlace(), "Origin and destination are the same place."),
    ],
)
def test_messages_use_the_prd_wording(exc: Exception, message: str) -> None:
    response = raising(exc)

    assert response.data["error"]["message"] == message
