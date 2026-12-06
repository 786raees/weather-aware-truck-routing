from collections.abc import Iterator

import pytest
from django.core.cache import cache

from truckwx.clients import http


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
