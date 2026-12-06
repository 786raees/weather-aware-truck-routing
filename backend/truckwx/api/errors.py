"""One error shape for every API failure (rule.md §6, ARCHITECTURE §2.5).

`{"error": {"code": "<snake_case>", "message": "<user-facing>", "details": {...}?}}`.
Upstream failures map to 502/503/504 or 422; only a bug reaches 500.
"""

import logging
import math
import uuid
from typing import Any, Final

from django.core.exceptions import PermissionDenied
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from truckwx.clients.errors import (
    NoRouteFound,
    UpstreamError,
    UpstreamRateLimited,
    UpstreamTimeout,
)
from truckwx.clients.http import RETRY_AFTER_CAP_S
from truckwx.services.deadline import SearchDeadlineExceeded

logger = logging.getLogger(__name__)

# Sent when the upstream's 429 named no wait; long enough to clear a per-second limit.
DEFAULT_RETRY_AFTER_S: Final = 60
MIN_RETRY_AFTER_S: Final = 1  # "Try again in 0 s" invites an immediate, still-limited retry
SERVICE_NAMES: Final = {
    "routing": "Route service",
    "geocoding": "Place search",
    "weather": "Weather service",
}


class SamePlace(exceptions.APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "same_place"
    default_detail = "Origin and destination are the same place."


def error_response(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> Response:
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return Response({"error": error}, status=status_code, headers=headers)


def _too_many(wait_s: int) -> str:
    """FR-24 gives ours and the upstream's rate limit the same message."""
    return f"Too many searches. Try again in {wait_s} s."


def _upstream_response(exc: UpstreamError) -> Response:
    if isinstance(exc, NoRouteFound):
        return error_response(422, "no_route", "No drivable route between these places.")
    service = SERVICE_NAMES.get(exc.upstream, "An upstream service")
    logger.warning("upstream %s failed: %s", exc.upstream, exc)
    if isinstance(exc, UpstreamTimeout):
        return error_response(
            504,
            "upstream_timeout",
            f"{service} is unavailable. Try again.",  # FR-24: same words as a failure
            {"upstream": exc.upstream},
        )
    if isinstance(exc, UpstreamRateLimited):
        asked = exc.retry_after_s if exc.retry_after_s is not None else DEFAULT_RETRY_AFTER_S
        wait = min(RETRY_AFTER_CAP_S, max(MIN_RETRY_AFTER_S, asked))
        return error_response(
            503,
            "upstream_quota_exhausted",
            _too_many(wait),
            {"upstream": exc.upstream, "retry_after_s": wait},
            {"Retry-After": str(wait)},
        )
    return error_response(
        502,
        "upstream_unavailable",
        f"{service} is unavailable. Try again.",
        {"upstream": exc.upstream},
    )


def _api_response(exc: exceptions.APIException, response: Response) -> Response:
    headers = {name: value for name, value in response.items() if name != "Content-Type"}
    if isinstance(exc, exceptions.ValidationError):
        detail = exc.detail if isinstance(exc.detail, dict) else {"non_field_errors": exc.detail}
        return error_response(
            400, "invalid_input", "Some fields are invalid.", {"fields": detail}, headers
        )
    if isinstance(exc, exceptions.Throttled):
        wait = max(MIN_RETRY_AFTER_S, math.ceil(exc.wait or 0))
        headers["Retry-After"] = str(wait)
        return error_response(
            429,
            "rate_limited",
            _too_many(wait),
            {"retry_after_s": wait},
            headers,
        )
    codes = exc.get_codes()  # a code passed to the exception, else its class default
    code = codes if isinstance(codes, str) else exc.default_code
    return error_response(response.status_code, code, str(exc.detail), None, headers)


def exception_handler(exc: Exception, context: dict[str, Any]) -> Response:
    """DRF `EXCEPTION_HANDLER`: every failure in a DRF view leaves in the error shape."""
    if isinstance(exc, UpstreamError):
        return _upstream_response(exc)
    if isinstance(exc, SearchDeadlineExceeded):
        return error_response(
            504, "search_deadline_exceeded", "The search took too long. Try again."
        )
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, PermissionDenied):
        exc = exceptions.PermissionDenied()
    response = drf_exception_handler(exc, context)
    if isinstance(exc, exceptions.APIException) and response is not None:
        return _api_response(exc, response)
    request_id = uuid.uuid4().hex
    logger.error("internal_error request_id=%s", request_id, exc_info=exc)
    return error_response(
        500,
        "internal_error",
        "Something went wrong on our side. Try again.",
        {"request_id": request_id},
    )
