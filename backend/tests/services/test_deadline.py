import pytest

from truckwx.services.deadline import SEARCH_DEADLINE_S, Deadline, SearchDeadlineExceeded


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_default_budget_is_25_seconds() -> None:
    clock = Clock()
    assert SEARCH_DEADLINE_S == 25
    assert Deadline(clock=clock).remaining() == 25


def test_remaining_counts_down_and_stops_at_zero() -> None:
    clock = Clock()
    deadline = Deadline(25, clock=clock)
    clock.now += 24
    assert deadline.remaining() == 1
    assert deadline.check() == 1
    clock.now += 5
    assert deadline.remaining() == 0


def test_check_raises_once_spent() -> None:
    clock = Clock()
    deadline = Deadline(25, clock=clock)
    clock.now += 25
    with pytest.raises(SearchDeadlineExceeded):
        deadline.check()
