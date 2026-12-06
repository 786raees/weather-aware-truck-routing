"""Per-request time budget (NFR-P6): every client call is capped to what is left of it."""

import time
from collections.abc import Callable
from typing import Final

SEARCH_DEADLINE_S: Final = 25.0
# Place search is a single autocomplete call that the user is waiting on while typing: a hung
# upstream must come back as a geocoding timeout well before the search deadline.
PLACES_DEADLINE_S: Final = 10.0
# Geoapify's slowest measured answer, a bare street address ("1600 pennsylvania"), took
# 6.6-7.6 s (2026-12-06); a shorter cap turned it into a 504 every time.
PLACES_ATTEMPT_TIMEOUT_S: Final = 8.0


class SearchDeadlineExceeded(Exception):
    """The request ran out of its budget; the API answers 504."""


class Deadline:
    def __init__(
        self, seconds: float = SEARCH_DEADLINE_S, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._clock = clock
        self._end = clock() + seconds

    def remaining(self) -> float:
        """Seconds left, never below 0."""
        return max(0.0, self._end - self._clock())

    def check(self) -> float:
        """Seconds left; raises `SearchDeadlineExceeded` once none are."""
        left = self.remaining()
        if left <= 0:
            raise SearchDeadlineExceeded
        return left
