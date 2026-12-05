from django.http import HttpRequest, HttpResponse
from django.test import RequestFactory

from config.middleware import strip_head_body


def respond(request: HttpRequest) -> HttpResponse:
    response = HttpResponse(b'{"status": "ok"}')
    response["Content-Length"] = "16"
    return response


def test_head_response_has_no_body_but_keeps_headers() -> None:
    response = strip_head_body(respond)(RequestFactory().head("/api/v1/health"))

    assert response.content == b""
    assert response["Content-Length"] == "16"


def test_get_response_keeps_its_body() -> None:
    response = strip_head_body(respond)(RequestFactory().get("/api/v1/health"))

    assert response.content == b'{"status": "ok"}'
