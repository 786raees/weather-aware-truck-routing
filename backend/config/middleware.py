from collections.abc import Callable

from django.http import HttpRequest, HttpResponse, HttpResponseBase


def strip_head_body(
    get_response: Callable[[HttpRequest], HttpResponseBase],
) -> Callable[[HttpRequest], HttpResponseBase]:
    """Drop the body of HEAD responses: Django's WSGI handler would send it, which HTTP forbids."""

    def middleware(request: HttpRequest) -> HttpResponseBase:
        response = get_response(request)
        if request.method == "HEAD" and isinstance(response, HttpResponse):
            response.content = b""  # Content-Length still describes the GET body, as HTTP allows
        return response

    return middleware
