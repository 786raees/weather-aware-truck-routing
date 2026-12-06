from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.core.cache import cache

from truckwx.clients import http
from truckwx.services import routes


@pytest.fixture(autouse=True)
def _empty_cache() -> Iterator[None]:
    # Weather series and quota counters live in the process cache; no test may see another's.
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Retry backoffs are recorded instead of slept."""
    waited: list[float] = []
    monkeypatch.setattr(http, "_sleep", waited.append)
    return waited


class JoiningExecutor(ThreadPoolExecutor):
    """Waits for its threads on shutdown, so no speculative call outlives a test's mocks."""

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
        super().shutdown(wait=True)


@pytest.fixture(autouse=True)
def _join_route_threads(monkeypatch: pytest.MonkeyPatch) -> None:
    # /routes leaves unneeded via-point calls running; a test must not end before they do.
    monkeypatch.setattr(routes, "ThreadPoolExecutor", JoiningExecutor)
