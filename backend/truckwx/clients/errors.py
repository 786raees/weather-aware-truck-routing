"""Typed upstream failures. The API maps each one to the error shape (ARCHITECTURE §2.5)."""


class UpstreamError(Exception):
    """An external API call failed; `upstream` names it (`weather`, `routing`, `geocoding`)."""

    def __init__(self, upstream: str, message: str = "") -> None:
        super().__init__(message or f"{upstream} request failed")
        self.upstream = upstream


class UpstreamTimeout(UpstreamError):
    """No response in time, after the one retry."""


class UpstreamUnavailable(UpstreamError):
    """5xx after the one retry, or the connection failed."""


class UpstreamRateLimited(UpstreamError):
    """429 that was not retried, or still 429 after the retry."""

    def __init__(self, upstream: str, retry_after_s: int | None = None) -> None:
        super().__init__(upstream, f"{upstream} rate limited (retry after {retry_after_s} s)")
        self.retry_after_s = retry_after_s


class UpstreamBadResponse(UpstreamError):
    """The upstream answered, but not with what we asked for (status, shape or units)."""


class NoRouteFound(UpstreamError):
    """The routing provider found no drivable route."""
