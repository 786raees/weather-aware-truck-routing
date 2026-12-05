from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse


def spa_index(request: HttpRequest) -> HttpResponse:
    """Serve the SPA shell for every non-API path WhiteNoise did not match (client routing)."""
    index = settings.FRONTEND_DIST / "index.html"
    if not index.is_file():
        raise Http404("Frontend build not found; run `npm run build` in frontend/.")
    response = HttpResponse(index.read_bytes(), content_type="text/html; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    return response
