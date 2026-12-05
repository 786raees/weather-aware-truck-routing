from django.conf import settings
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from truckwx import __version__


def _key_status(key: str) -> str:
    return "configured" if key else "missing"


@api_view(["GET", "HEAD"])
def health(request: Request) -> Response:
    """Liveness plus which upstream keys are present (never their values)."""
    return Response(
        {
            "status": "ok",
            "version": __version__,
            "upstreams": {
                "routing": _key_status(settings.TOMTOM_API_KEY),
                "geocoding": _key_status(settings.GEOAPIFY_API_KEY),
                "weather": "configured_paid" if settings.OPEN_METEO_API_KEY else "configured_free",
            },
        }
    )


@csrf_exempt
def not_found(request: HttpRequest) -> JsonResponse:
    """Unknown `/api/` paths answer in the rule.md section 6 error shape, never an HTML page."""
    return JsonResponse(
        {"error": {"code": "not_found", "message": "No API endpoint at this path."}},
        status=404,
    )
