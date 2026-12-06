from django.conf import settings
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.request import Request
from rest_framework.response import Response

from truckwx import __version__
from truckwx.api.serializers import PlacesQuery
from truckwx.api.throttling import PlacesThrottle
from truckwx.services import places as places_service
from truckwx.services.deadline import PLACES_DEADLINE_S, Deadline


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


@api_view(["GET", "HEAD"])
@throttle_classes([PlacesThrottle])
def places(request: Request) -> Response:
    """Lower-48 place suggestions with their IANA timezone (ARCHITECTURE §3.2)."""
    query = PlacesQuery(data=request.query_params)
    query.is_valid(raise_exception=True)
    return Response(
        {"results": places_service.search(query.validated_data["q"], Deadline(PLACES_DEADLINE_S))}
    )
