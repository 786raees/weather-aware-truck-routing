import time
from zoneinfo import ZoneInfo

from django.conf import settings
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.request import Request
from rest_framework.response import Response

from truckwx import __version__
from truckwx.api.serializers import (
    AssessmentRequest,
    HeatmapRequest,
    PlacesQuery,
    RoutesRequest,
    assessment_body,
    heatmap_body,
)
from truckwx.api.throttling import PlacesThrottle, RoutesThrottle, ScoringThrottle
from truckwx.domain.thresholds import TRUCK_GROSS_LB
from truckwx.services import assessment as assessment_service
from truckwx.services import heatmap as heatmap_service
from truckwx.services import places as places_service
from truckwx.services import routes as routes_service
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


@api_view(["POST"])
@throttle_classes([RoutesThrottle])
def routes(request: Request) -> Response:
    """Up to 3 distinct truck routes, A/B/C by travel time (ARCHITECTURE §3.3). Never cached."""
    started = time.perf_counter()
    query = RoutesRequest(data=request.data)
    query.is_valid(raise_exception=True)
    origin, destination = query.validated_data["origin"], query.validated_data["destination"]
    body = routes_service.find_routes(
        (origin["lon"], origin["lat"]), (destination["lon"], destination["lat"]), Deadline()
    )
    elapsed_ms = (time.perf_counter() - started) * 1000
    return Response(
        {
            **body,
            "profile": {"mode": "truck", "gross_weight_lb": TRUCK_GROSS_LB},
            "attribution": routes_service.ATTRIBUTION,
        },
        # Server time without the network, so NFR-P3 can be measured from anywhere
        # (scripts/measure_routes.py).
        headers={"Server-Timing": f"app;dur={elapsed_ms:.0f}"},
    )


@api_view(["POST"])
@throttle_classes([ScoringThrottle])
def assessments(request: Request) -> Response:
    """Checkpoints, summaries, ranking and explanation for a sent-back route set (§3.4)."""
    started = time.perf_counter()
    query = AssessmentRequest(data=request.data)
    query.is_valid(raise_exception=True)
    data = query.validated_data
    tz = ZoneInfo(data["timezone"])
    result = assessment_service.assess(
        data["routes"], data["departure_at"], tz, data["load_lb"], data["interval_mi"], Deadline()
    )
    body = assessment_body(result, data, tz)
    elapsed_ms = (time.perf_counter() - started) * 1000
    # Server time without the network, for NFR-P4/P5 (scripts/measure_assessments.py).
    return Response(body, headers={"Server-Timing": f"app;dur={elapsed_ms:.0f}"})


@api_view(["POST"])
@throttle_classes([ScoringThrottle])
def heatmap(request: Request) -> Response:
    """Corridor risk for 49 hours from departure, 4 layers, packed as base64 arrays (§3.5)."""
    started = time.perf_counter()
    query = HeatmapRequest(data=request.data)
    query.is_valid(raise_exception=True)
    data = query.validated_data
    result = heatmap_service.build(
        [route["coordinates"] for route in data["routes"]],
        data["departure_at"],
        data["load_lb"],
        Deadline(),
        heatmap_service.checkpoint_points(
            data["routes"], data["departure_at"], data["interval_mi"]
        ),
    )
    body = heatmap_body(result, ZoneInfo(data["timezone"]))
    elapsed_ms = (time.perf_counter() - started) * 1000
    # Server time without the network, for NFR-P4 (scripts/measure_assessments.py).
    return Response(body, headers={"Server-Timing": f"app;dur={elapsed_ms:.0f}"})
