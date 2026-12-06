"""Per-client-IP request limits over multi-minute windows (NFR-R4, ARCHITECTURE §2.5).

The client IP is DRF's `get_ident` with `NUM_PROXIES=1`: the last `X-Forwarded-For` entry,
which the hosting proxy sets, so addresses a client prepends are ignored. The history lives
in the process cache, so each server instance counts on its own (README, "Rate limits").
"""

from typing import Final

from rest_framework.request import Request
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

UNIT_S: Final = {"s": 1, "m": 60, "h": 3600, "d": 86400}


class WindowRateThrottle(SimpleRateThrottle):
    """Rates like `"300/10m"`; DRF's own parser only takes a single unit (`"300/m"`)."""

    def get_cache_key(self, request: Request, view: APIView) -> str:
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}

    def parse_rate(self, rate: str | None) -> tuple[int | None, int | None]:
        if rate is None:
            return None, None
        count, period = rate.split("/")
        return int(count), int(period[:-1] or 1) * UNIT_S[period[-1]]


class PlacesThrottle(WindowRateThrottle):
    scope = "places"


class RoutesThrottle(WindowRateThrottle):
    scope = "routes"


class ScoringThrottle(WindowRateThrottle):
    """Shared by `/assessments` and `/heatmap`: one search calls both."""

    scope = "scoring"
