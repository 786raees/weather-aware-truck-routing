import math
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor
from typing import Any

import httpx
import pytest
import respx
from pytest_django.fixtures import Settings

from tests.clients.tomtom_data import (
    BASE_URL,
    EAST,
    FAST_S,
    KEY,
    LAT0,
    LON,
    NO_ROUTE_BODY,
    STRAIGHT,
    URL_PATTERN,
    WEST,
    body,
    detour,
    path,
    route,
)
from tests.domain.routes import MILES_PER_DEGREE_LAT
from truckwx.clients import http
from truckwx.clients.errors import NoRouteFound, UpstreamError, UpstreamTimeout
from truckwx.clients.tomtom import RouteCandidate
from truckwx.domain.geometry import cumulative_miles, haversine_mi
from truckwx.services import routes
from truckwx.services.deadline import Deadline

ORIGIN = STRAIGHT[0]
DESTINATION = STRAIGHT[-1]
MIDPOINT = (LON, (ORIGIN[1] + DESTINATION[1]) / 2)
Answer = dict[str, Any] | httpx.Response | Exception


@pytest.fixture(autouse=True)
def _key(settings: Settings) -> None:
    settings.TOMTOM_API_KEY = KEY
    settings.TOMTOM_BASE_URL = BASE_URL


class FakeTomTom:
    """Answers each TomTom call by what it asks for, whatever order the calls are made in.

    The two calls without a via-point are `main` (route A alone) and `alts` (with two
    alternatives); `main` answers with the fastest route of the `alts` answer unless given.
    The trip runs due north, so a via-point west of it is the left side. The first try sits
    100 mi out on this 500 mi trip, the retry 125 mi. A call with no answer set fails.
    """

    def __init__(self, alts: Answer, main: Answer | None = None, **vias: Answer) -> None:
        if main is None:
            main = alts
            if isinstance(alts, dict):
                fastest = min(alts["routes"], key=lambda r: r["summary"]["travelTimeInSeconds"])
                main = body(fastest)
        self.answers = {"alts": alts, "main": main, **vias}
        self.asked: list[str] = []
        self.requests: dict[str, httpx.Request] = {}
        self.time = VirtualTime(self)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        locations = request.url.path.split("/")[4].split(":")
        if len(locations) == 2:
            name = "main" if request.url.params["maxAlternatives"] == "0" else "alts"
        else:
            lat, lon = map(float, locations[1].split(","))
            side = "left" if lon < LON else "right"
            name = side if haversine_mi(MIDPOINT, (lon, lat)) < 112 else f"{side}_retry"
        self.asked.append(name)
        self.requests[name] = request
        if SEARCH_CALLS:
            SEARCH_CALLS[-1] += 1
        answer = self.answers[name]
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)


class VirtualTime:
    """Stands in for the thread pool, `wait` and the clock: no thread, no real sleep.

    Each call runs at once, but its answer only shows at `at[name]` seconds after it was
    started (0 unless set). Waiting moves the clock on to the next answer, or to the end of
    the timeout, like real time would.
    """

    def __init__(self, fake: FakeTomTom) -> None:
        self.fake = fake
        self.now = 0.0
        self.at: dict[str, float] = {}
        self.log: list[str] = []
        self._due: dict[Future[Any], tuple[float, tuple[Any, Exception | None]]] = {}

    def __call__(self, max_workers: int) -> "VirtualTime":  # the ThreadPoolExecutor stand-in
        return self

    def submit(self, fn: Callable[..., Any], *args: Any) -> Future[Any]:  # noqa: ANN401
        future: Future[Any] = Future()
        outcome: tuple[Any, Exception | None]
        try:
            outcome = (fn(*args), None)
        except Exception as exc:
            outcome = (None, exc)  # the call's error belongs in its future
        name = self.fake.asked[-1]
        self.log.append(f"start {name}")
        self._due[future] = (self.now + self.at.get(name, 0.0), outcome)
        self._settle()
        return future

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
        pass

    def monotonic(self) -> float:
        return self.now

    def wait(
        self,
        futures: Iterable[Future[Any]],
        timeout: float | None = None,
        return_when: str = "ALL_COMPLETED",
    ) -> None:
        self.log.append("wait")
        due = [self._due[f][0] for f in futures if not f.done()]
        if due:
            until = min(due) if return_when == FIRST_COMPLETED else max(due)
            if timeout is not None:
                until = min(until, self.now + timeout)
            self.now = max(self.now, until)
            self._settle()

    def _settle(self) -> None:
        for future, (when, (result, error)) in self._due.items():
            if when <= self.now and not future.done():
                if error is None:
                    future.set_result(result)
                else:
                    future.set_exception(error)


@pytest.fixture
def tomtom(
    respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[..., FakeTomTom]]:
    """Install a FakeTomTom on virtual time; every search is held to 5 TomTom HTTP requests,
    the shared client's retries included (NFR-R5). The virtual clock is `fake.time`.
    """
    call = respx_mock.get(url__regex=URL_PATTERN)
    SEARCH_CALLS.clear()

    def install(alts: Answer, main: Answer | None = None, **vias: Answer) -> FakeTomTom:
        fake = FakeTomTom(alts, main, **vias)
        monkeypatch.setattr(routes, "ThreadPoolExecutor", fake.time)
        monkeypatch.setattr(routes, "wait", fake.time.wait)
        monkeypatch.setattr(routes, "monotonic", fake.time.monotonic)
        call.mock(side_effect=fake)
        return fake

    yield install
    assert max(SEARCH_CALLS, default=0) <= 5


SEARCH_CALLS: list[int] = []  # TomTom HTTP requests made by each find() of the current test


def find() -> dict[str, Any]:
    SEARCH_CALLS.append(0)
    return routes.find_routes(ORIGIN, DESTINATION, Deadline(25, clock=lambda: 0.0))


def via(fake: FakeTomTom, name: str) -> tuple[float, float]:
    """The via-point of the named call as (lon, lat)."""
    lat, lon = map(float, fake.requests[name].url.path.split("/")[4].split(":")[1].split(","))
    return lon, lat


def ids(result: dict[str, Any]) -> list[str]:
    return [r["id"] for r in result["routes"]]


def durations(result: dict[str, Any]) -> list[float]:
    return [r["duration_s"] for r in result["routes"]]


ONE = body(route(STRAIGHT, FAST_S))
DUP = body(route(detour(0.05), FAST_S * 1.05, legs=2))  # 95% shared with STRAIGHT
EAST_VIA = body(route(EAST, FAST_S * 1.1, legs=2))
WEST_VIA = body(route(WEST, FAST_S * 1.2, legs=2))
THREE = body(route(WEST, FAST_S * 1.3), route(STRAIGHT, FAST_S), route(EAST, FAST_S * 1.1))
ONLY_2 = {"code": "fewer_routes", "message": "Only 2 distinct routes exist between these places."}
IN_TIME_2 = {
    "code": "fewer_routes_in_time",
    "message": "Showing the 2 routes found in time; more may exist.",
}


def test_three_distinct_routes_come_back_as_a_b_c_by_duration(tomtom: Any) -> None:  # noqa: ANN401
    roads = (("US-287 N", 0, 400), ("I-25 N", 400, 1000))
    main = body(
        route(WEST, FAST_S * 1.3),
        route(STRAIGHT, FAST_S, roads=roads),
        route(EAST, FAST_S * 1.1),
    )
    tomtom(main, left=DUP, right=DUP)

    result = find()

    assert ids(result) == ["A", "B", "C"]
    assert durations(result) == [30_000, 33_000, 39_000]
    assert result["routes"][0]["roads"] == ["US-287 N", "I-25 N"]
    assert result["routes"][0]["length_mi"] == pytest.approx(500.0, abs=0.1)
    assert result["notice"] is None


def test_route_payload_shape(tomtom: Any) -> None:  # noqa: ANN401
    tomtom(THREE, left=DUP, right=DUP)

    for r in find()["routes"]:
        assert set(r) == {"id", "roads", "length_mi", "duration_s", "coordinates", "cum_s"}
        assert len(r["cum_s"]) == len(r["coordinates"])
        assert all(a <= b for a, b in zip(r["cum_s"], r["cum_s"][1:], strict=False))
        assert r["cum_s"][0] == 0
        assert r["cum_s"][-1] == r["duration_s"]
        for lon, lat in r["coordinates"]:
            assert round(lon, 5) == lon
            assert round(lat, 5) == lat
            assert -101 < lon < -99 and 32 < lat < 41  # [lon, lat], not [lat, lon]


def test_all_four_first_calls_start_before_any_answer_is_awaited(
    tomtom: Any,  # noqa: ANN401
) -> None:
    fake = tomtom(ONE, left=EAST_VIA, right=WEST_VIA)

    assert len(find()["routes"]) == 3
    first = fake.time.log[:5]
    assert sorted(first[:4]) == ["start alts", "start left", "start main", "start right"]
    assert first[4] == "wait"


def test_one_route_then_two_distinct_via_routes_gives_three(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(ONE, left=EAST_VIA, right=WEST_VIA)

    result = find()

    assert sorted(fake.asked) == ["alts", "left", "main", "right"]
    assert len(result["routes"]) == 3
    assert result["notice"] is None
    for name in ("main", "left", "right"):
        assert fake.requests[name].url.params["maxAlternatives"] == "0"
    assert fake.requests["alts"].url.params["maxAlternatives"] == "2"


def test_via_points_sit_left_and_right_of_the_midpoint(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(ONE, left=EAST_VIA, right=WEST_VIA)

    find()

    left, right = via(fake, "left"), via(fake, "right")
    for point in (left, right):
        assert point[1] == pytest.approx(MIDPOINT[1])  # due north: offsets go east-west
        assert haversine_mi(MIDPOINT, point) == pytest.approx(100, rel=1e-3)  # 20% of 500
    assert left[0] < LON < right[0]  # left is west when heading north


def test_main_routes_are_preferred_over_faster_via_routes(tomtom: Any) -> None:  # noqa: ANN401
    faster_via = body(route(path(detours=((150.0, 350.0, -40.0),)), FAST_S * 0.9, legs=2))
    tomtom(THREE, left=faster_via, right=faster_via)

    assert durations(find()) == [30_000, 33_000, 39_000]


def test_three_alternatives_back_in_time_are_the_answer_at_once(
    tomtom: Any,  # noqa: ANN401
) -> None:
    fake = tomtom(THREE, left=DUP, right=DUP)
    fake.time.at.update(alts=2.0, main=0.5, left=2.5, right=2.5)

    result = find()

    assert durations(result) == [30_000, 33_000, 39_000]
    assert fake.time.now == 2.0  # the via calls were not waited for


def test_short_alternatives_are_topped_up_from_via_routes(tomtom: Any) -> None:  # noqa: ANN401
    two = body(route(STRAIGHT, FAST_S), route(EAST, FAST_S * 1.1))
    fake = tomtom(two, left=WEST_VIA, right=DUP)
    fake.time.at.update(alts=1.0, main=0.5, left=1.5, right=1.5)

    result = find()

    assert durations(result) == [30_000, 33_000, 36_000]
    assert fake.time.now == 1.5


def test_a_fourth_distinct_route_is_left_out(tomtom: Any) -> None:  # noqa: ANN401
    two = body(route(STRAIGHT, FAST_S), route(EAST, FAST_S * 1.1))
    far_east = body(route(path(detours=((100.0, 400.0, 50.0),)), FAST_S * 1.15, legs=2))
    tomtom(two, left=WEST_VIA, right=far_east)

    # Four distinct routes; the faster via route fills the third place.
    assert durations(find()) == [30_000, 33_000, 34_500]


def test_at_the_budget_route_a_and_the_via_routes_back_are_the_answer(
    tomtom: Any,  # noqa: ANN401
) -> None:
    fake = tomtom(THREE, left=EAST_VIA, right=WEST_VIA)
    fake.time.at.update(alts=5.0, main=0.5, left=1.0, right=1.0)

    result = find()

    # A and both via routes (36,000 s), not the late alternatives (39,000 s).
    assert durations(result) == [30_000, 33_000, 36_000]
    assert fake.time.now == routes.ROUTES_BUDGET_S == 2.7


def test_via_routes_not_back_by_the_budget_are_dropped_and_not_retried(
    tomtom: Any,  # noqa: ANN401
) -> None:
    fake = tomtom(THREE, left=EAST_VIA, right=WEST_VIA, right_retry=WEST_VIA)
    fake.time.at.update(alts=5.0, main=0.5, left=1.0, right=3.0)

    result = find()

    assert durations(result) == [30_000, 33_000]
    assert result["notice"] == IN_TIME_2  # the right side's answer was dropped, not seen
    assert fake.time.now == 2.7
    assert sorted(fake.asked) == ["alts", "left", "main", "right"]


def test_a_via_route_back_exactly_at_the_budget_is_used(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(THREE, left=EAST_VIA, right=WEST_VIA)
    fake.time.at.update(alts=5.0, main=0.5, left=1.0, right=2.7)

    result = find()

    assert durations(result) == [30_000, 33_000, 36_000]
    assert fake.time.now == routes.ROUTES_BUDGET_S


def test_a_via_call_failing_after_the_answer_is_ignored(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(THREE, left=EAST_VIA, right=httpx.Response(503))
    fake.time.at.update(alts=5.0, main=0.5, left=1.0, right=3.0)

    result = find()

    # Answered at the budget with 2 routes; the right side's failure at 3.0 s came later.
    assert durations(result) == [30_000, 33_000]
    assert result["notice"] == IN_TIME_2
    assert fake.time.now == routes.ROUTES_BUDGET_S


def test_route_a_late_is_waited_for_and_then_answered_with_what_is_back(
    tomtom: Any,  # noqa: ANN401
) -> None:
    fake = tomtom(THREE, left=EAST_VIA, right=WEST_VIA)
    fake.time.at.update(alts=5.0, main=3.5, left=1.0, right=4.0)

    result = find()

    assert durations(result) == [30_000, 33_000]  # the right via route was still out
    assert fake.time.now == 3.5


def test_route_a_failing_falls_back_on_the_alternatives(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(THREE, main=httpx.Response(503), left=DUP, right=DUP)
    fake.time.at.update(alts=4.0)

    result = find()

    assert durations(result) == [30_000, 33_000, 39_000]
    assert fake.time.now == 4.0


def test_every_call_failing_raises_route_a_error(tomtom: Any) -> None:  # noqa: ANN401
    failed = httpx.Response(503)
    tomtom(failed, main=httpx.ReadTimeout("slow"), left=failed, right=failed)

    with pytest.raises(UpstreamTimeout):  # route A's error, not a via call's 503
        find()


def test_both_main_calls_failing_still_answer_with_a_via_route(
    tomtom: Any,  # noqa: ANN401
) -> None:
    failed = httpx.Response(503)
    tomtom(failed, main=failed, left=EAST_VIA, right=failed)

    result = find()

    assert durations(result) == [33_000]
    assert result["notice"] == {
        "code": "fewer_routes_in_time",
        "message": "Showing the 1 route found in time; more may exist.",
    }


def test_no_route_from_a_main_call_is_raised_at_once(tomtom: Any) -> None:  # noqa: ANN401
    no_route = httpx.Response(400, json=NO_ROUTE_BODY)
    fake = tomtom(THREE, main=no_route, left=EAST_VIA, right=WEST_VIA)
    fake.time.at.update(main=0.2, alts=9.0, left=1.0, right=1.0)

    with pytest.raises(NoRouteFound):
        find()
    assert fake.time.now == 0.2  # not the budget, not the cap


@pytest.mark.parametrize(
    "failure",
    [httpx.Response(503), httpx.Response(429, headers={"Retry-After": "1"})],
    ids=["5xx", "429-retry-after"],
)
def test_only_route_a_retries_in_the_client_and_the_search_sends_5_requests(
    tomtom: Any,  # noqa: ANN401
    failure: httpx.Response,
) -> None:
    fake = tomtom(failure, main=failure, left=failure, right=failure)

    with pytest.raises(UpstreamError):
        find()
    # Route A's retry took the one spare request; the speculative calls were sent once.
    assert sorted(fake.asked) == ["alts", "left", "main", "main", "right"]


def test_route_a_retry_takes_the_spare_request_from_the_via_retry(
    tomtom: Any,  # noqa: ANN401
) -> None:
    fake = tomtom(ONE, main=httpx.Response(503), left=DUP, right=DUP, left_retry=WEST_VIA)

    result = find()

    assert sorted(fake.asked) == ["alts", "left", "main", "main", "right"]  # no left_retry
    assert len(result["routes"]) == 1


@pytest.mark.parametrize(("first_round_s", "retried"), [(1.0, True), (1.5, False)])
def test_a_retry_runs_only_if_it_can_be_back_within_the_budget(
    tomtom: Any,  # noqa: ANN401
    first_round_s: float,
    retried: bool,
) -> None:
    fake = tomtom(ONE, left=DUP, right=DUP, left_retry=WEST_VIA)
    fake.time.at.update(alts=first_round_s, main=first_round_s)
    fake.time.at.update(left=first_round_s, right=first_round_s, left_retry=first_round_s)

    result = find()

    # 1.0 s leaves 1.7 s for a retry like it; 1.5 s leaves 1.2 s, too little.
    assert ("left_retry" in fake.asked) is retried
    assert len(result["routes"]) == (2 if retried else 1)


def test_a_retry_back_in_the_grace_period_is_used(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(ONE, left=DUP, right=DUP, left_retry=WEST_VIA)
    fake.time.at.update(alts=0.5, main=0.5, left=0.5, right=0.5, left_retry=3.0)

    result = find()

    # One route at the budget: the retry already in flight is waited for.
    assert len(result["routes"]) == 2
    assert fake.time.now == 3.5


@pytest.mark.parametrize(
    ("at", "count", "answered_at"),
    [
        ({"right": 3.0, "left": 4.0}, 2, 3.0),  # a via route at 3.0 s makes 2
        ({"right": 5.0, "left": 5.0}, 1, 4.5),  # nothing by the cap: 1 route at 4.5 s
    ],
)
def test_with_one_route_at_the_budget_in_flight_calls_are_waited_for_up_to_the_cap(
    tomtom: Any,  # noqa: ANN401
    at: dict[str, float],
    count: int,
    answered_at: float,
) -> None:
    fake = tomtom(THREE, left=WEST_VIA, right=EAST_VIA)
    fake.time.at.update(alts=6.0, main=0.5, **at)

    result = find()

    assert len(result["routes"]) == count
    assert fake.time.now == answered_at
    if count == 1:
        assert result["notice"] == {
            "code": "fewer_routes_in_time",
            "message": "Showing the 1 route found in time; more may exist.",
        }


def test_alternatives_in_the_grace_period_are_the_answer(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(THREE, left=DUP, right=DUP)
    fake.time.at.update(alts=3.8, main=0.5, left=4.0, right=4.0)

    result = find()

    assert durations(result) == [30_000, 33_000, 39_000]
    assert fake.time.now == 3.8


def test_with_no_main_route_by_the_cap_one_via_route_is_the_answer_despite_a_failed_side(
    tomtom: Any,  # noqa: ANN401
) -> None:
    fake = tomtom(THREE, left=httpx.Response(503), right=EAST_VIA)
    fake.time.at.update(main=8.0, alts=9.0, left=1.0, right=1.0)

    result = find()

    assert durations(result) == [33_000]
    assert result["notice"] == {
        "code": "fewer_routes_in_time",
        "message": "Showing the 1 route found in time; more may exist.",
    }
    assert fake.time.now == 4.5


def test_with_no_main_route_by_the_cap_the_via_routes_are_the_answer(
    tomtom: Any,  # noqa: ANN401
) -> None:
    fake = tomtom(THREE, left=WEST_VIA, right=EAST_VIA)
    fake.time.at.update(main=8.0, alts=9.0, left=1.0, right=1.0)

    result = find()

    assert durations(result) == [33_000, 36_000]  # the two via routes
    assert result["notice"] == IN_TIME_2
    assert fake.time.now == routes.ROUTES_GRACE_CAP_S == 4.5


@pytest.mark.parametrize(
    "vias",
    [
        {"left": WEST_VIA, "right": EAST_VIA},  # still out at the cap
        {"left": httpx.Response(503), "right": httpx.Response(503)},  # failed at 1.0 s
    ],
    ids=["vias-late", "vias-failed"],
)
def test_with_no_route_at_all_by_the_cap_routing_timed_out(
    tomtom: Any,  # noqa: ANN401
    vias: dict[str, Answer],
) -> None:
    fake = tomtom(THREE, **vias)
    late = 6.0 if vias["left"] is WEST_VIA else 1.0
    fake.time.at.update(main=8.0, alts=9.0, left=late, right=late)

    with pytest.raises(UpstreamTimeout) as info:
        find()
    assert info.value.upstream == "routing"
    assert fake.time.now == 4.5


def test_only_n_exist_is_said_when_every_call_answered(tomtom: Any) -> None:  # noqa: ANN401
    # Alternatives, both via-points and the retry all answered: two routes is all there is.
    fake = tomtom(ONE, left=DUP, right=EAST_VIA, left_retry=DUP)
    fake.time.at.update(alts=1.0, main=0.5, left=1.0, right=1.0, left_retry=1.0)

    result = find()

    assert "left_retry" in fake.asked
    assert result["notice"] == ONLY_2


@pytest.mark.parametrize(
    ("alts", "at", "answered_at"),
    [
        (ONE, {"alts": 3.0}, 2.7),  # the alternatives still out: answered from route A
        (httpx.Response(503), {}, 1.0),  # the alternatives failed; the left retry answered
        (ONE, {"alts": 1.0, "left_retry": 3.0}, 2.7),  # the retry still out
    ],
    ids=["alternatives-late", "alternatives-failed", "retry-late"],
)
def test_found_in_time_is_said_when_a_call_did_not_answer(
    tomtom: Any,  # noqa: ANN401
    alts: Answer,
    at: dict[str, float],
    answered_at: float,
) -> None:
    fake = tomtom(alts, main=body(route(STRAIGHT, FAST_S)), left=DUP, right=EAST_VIA)
    fake.answers["left_retry"] = DUP
    fake.time.at.update(main=0.5, left=1.0, right=1.0, **at)

    result = find()

    assert durations(result) == [30_000, 33_000]
    assert result["notice"] == IN_TIME_2
    assert fake.time.now == answered_at


def test_alternatives_failing_in_the_grace_wait_end_it(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(httpx.Response(503), main=ONE, left=DUP, right=DUP)
    fake.time.at.update(alts=3.5, main=0.5, left=1.0, right=1.0)

    result = find()

    # One route at the budget, so the grace wait ran; the failed alternatives ended it.
    assert len(result["routes"]) == 1
    assert result["notice"] == {
        "code": "fewer_routes_in_time",
        "message": "Showing the 1 route found in time; more may exist.",
    }
    assert fake.time.now == 3.5


def test_on_real_threads_the_answer_does_not_wait_for_a_late_call(
    respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Real threads and clock: conftest's executor joins on shutdown, this test must not.
    monkeypatch.setattr(routes, "ThreadPoolExecutor", ThreadPoolExecutor)
    monkeypatch.setattr(routes, "ROUTES_BUDGET_S", 0.3)
    fake = FakeTomTom(THREE, main=ONE, left=EAST_VIA, right=WEST_VIA)
    delays = {"alts": 1.0, "right": 0.6}

    def slow(request: httpx.Request) -> httpx.Response:
        response = fake(request)
        name = next(name for name, asked in fake.requests.items() if asked is request)
        time.sleep(delays.get(name, 0.0))
        return response

    respx_mock.get(url__regex=URL_PATTERN).mock(side_effect=slow)
    alts_prepared: list[int] = []
    alts_done = threading.Event()
    ready = routes._ready

    def spy(found: list[RouteCandidate], tier: int, answered: threading.Event) -> Any:  # noqa: ANN401
        candidates = ready(found, tier, answered)
        if len(found) == 3:  # only the alternatives call answers with three routes
            alts_prepared.append(len(candidates))
            alts_done.set()
        return candidates

    monkeypatch.setattr(routes, "_ready", spy)

    start = time.monotonic()
    result = find()
    elapsed = time.monotonic() - start

    # Answered at the 0.3 s budget with route A and the left via route, not at 1.0 s.
    assert durations(result) == [30_000, 33_000]
    assert result["notice"] == IN_TIME_2
    assert elapsed < 0.9
    assert alts_done.wait(5)
    assert alts_prepared == [0]  # the late alternatives were not prepared


def _main_call_kind(request: httpx.Request) -> str | None:
    """ "main" for route A's request, "alts" for the alternatives, None for a via-point."""
    if request.url.path.split("/")[4].count(":") != 1:
        return None
    return "main" if request.url.params["maxAlternatives"] == "0" else "alts"


def _when_route_a_is_done(monkeypatch: pytest.MonkeyPatch) -> threading.Event:
    """An event set once route A's call (with its retry, if any) has ended."""
    done = threading.Event()
    main_call = routes._main_call

    def spy(waypoints: list[Any], max_alternatives: int, *rest: Any) -> Any:  # noqa: ANN401
        try:
            return main_call(waypoints, max_alternatives, *rest)
        finally:
            if max_alternatives == 0:
                done.set()

    monkeypatch.setattr(routes, "_main_call", spy)
    return done


def test_on_real_threads_no_request_goes_out_after_the_answer(
    respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(routes, "ThreadPoolExecutor", ThreadPoolExecutor)
    fake = FakeTomTom(THREE, main=httpx.Response(503), left=DUP, right=DUP)

    def slow(request: httpx.Request) -> httpx.Response:
        response = fake(request)
        two_places = request.url.path.split("/")[4].count(":") == 1
        if two_places and request.url.params["maxAlternatives"] == "0":
            time.sleep(0.5)  # route A fails after the alternatives were the answer
        return response

    respx_mock.get(url__regex=URL_PATTERN).mock(side_effect=slow)
    route_a_done = threading.Event()
    main_call = routes._main_call

    def spy(waypoints: list[Any], max_alternatives: int, *rest: Any) -> Any:  # noqa: ANN401
        try:
            return main_call(waypoints, max_alternatives, *rest)
        finally:
            if max_alternatives == 0:
                route_a_done.set()

    monkeypatch.setattr(routes, "_main_call", spy)

    assert len(find()["routes"]) == 3
    assert route_a_done.wait(5)
    # Its 503 came after the answer, so the spare request was not taken for a retry.
    assert fake.asked.count("main") == 1


def test_on_real_threads_a_retry_still_backing_off_is_not_sent_after_the_answer(
    respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(routes, "ThreadPoolExecutor", ThreadPoolExecutor)
    backing_off = threading.Event()

    def sleep(seconds: float) -> None:  # the client's real wait, flagged when it starts
        backing_off.set()
        time.sleep(seconds)

    monkeypatch.setattr(http, "_sleep", sleep)
    rate_limited = httpx.Response(429, headers={"Retry-After": "1"})
    fake = FakeTomTom(THREE, main=rate_limited, left=DUP, right=DUP)

    def gated(request: httpx.Request) -> httpx.Response:
        response = fake(request)
        if _main_call_kind(request) == "alts":
            assert backing_off.wait(5)  # the answer comes while route A waits out 1 s
        return response

    respx_mock.get(url__regex=URL_PATTERN).mock(side_effect=gated)
    route_a_done = _when_route_a_is_done(monkeypatch)

    assert len(find()["routes"]) == 3
    assert route_a_done.wait(5)  # about 1 s after the 429
    # The retry was due after the answer: it is refused, not sent.
    assert fake.asked.count("main") == 1


def test_two_routes_at_the_budget_get_no_grace(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(THREE, left=EAST_VIA, right=WEST_VIA)
    fake.time.at.update(alts=3.0, main=0.5, left=1.0, right=3.0)

    result = find()

    assert durations(result) == [30_000, 33_000]
    assert fake.time.now == routes.ROUTES_BUDGET_S


def test_alternatives_with_one_route_still_wait_for_the_via_routes(
    tomtom: Any,  # noqa: ANN401
) -> None:
    # TomTom's own answer has no alternative here, so the via route in flight is waited for.
    fake = tomtom(ONE, left=EAST_VIA, right=DUP)
    fake.time.at.update(alts=1.0, main=0.5, left=3.2, right=1.0)

    result = find()

    assert len(result["routes"]) == 2
    assert fake.time.now == 3.2


@pytest.mark.parametrize(
    ("main", "count", "message"),
    [
        (ONE, 1, "Only 1 distinct route exists between these places."),
        (
            body(route(STRAIGHT, FAST_S), route(EAST, FAST_S)),
            2,
            "Only 2 distinct routes exist between these places.",
        ),
    ],
)
def test_via_routes_that_overlap_give_fewer_routes_never_a_duplicate(
    tomtom: Any,  # noqa: ANN401
    main: dict[str, Any],
    count: int,
    message: str,
) -> None:
    fake = tomtom(main, left=DUP, right=DUP, left_retry=DUP, right_retry=DUP)

    result = find()

    assert len(fake.asked) == 5  # main, alts, one try per side, one wider retry (the cap)
    assert len(result["routes"]) == count
    assert result["notice"] == {"code": "fewer_routes", "message": message}


def test_the_retry_goes_further_out(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(ONE, left=DUP, right=DUP, left_retry=DUP, right_retry=DUP)

    find()

    offsets = {name: haversine_mi(MIDPOINT, via(fake, name)) for name in fake.requests}
    del offsets["main"], offsets["alts"]
    # 20% then 25% of 500 mi; the 5-call cap leaves room for one retry, left first.
    assert offsets == pytest.approx({"left": 100, "right": 100, "left_retry": 125}, rel=1e-3)
    assert via(fake, "left_retry")[0] < via(fake, "left")[0] < LON


def test_only_the_side_that_failed_is_retried(tomtom: Any) -> None:  # noqa: ANN401
    fake = tomtom(ONE, left=WEST_VIA, right=DUP, right_retry=EAST_VIA)

    result = find()

    assert sorted(fake.asked) == ["alts", "left", "main", "right", "right_retry"]
    assert len(result["routes"]) == 3


def test_no_retry_once_three_routes_are_found(tomtom: Any) -> None:  # noqa: ANN401
    main = body(route(STRAIGHT, FAST_S), route(EAST, FAST_S * 1.1))
    fake = tomtom(main, left=WEST_VIA, right=DUP)

    assert len(find()["routes"]) == 3
    assert sorted(fake.asked) == ["alts", "left", "main", "right"]


def test_a_via_point_without_a_route_counts_as_a_failed_try(tomtom: Any) -> None:  # noqa: ANN401
    no_route = httpx.Response(400, json=NO_ROUTE_BODY)
    fake = tomtom(ONE, left=no_route, right=EAST_VIA, left_retry=WEST_VIA)

    result = find()

    assert sorted(fake.asked) == ["alts", "left", "left_retry", "main", "right"]
    assert len(result["routes"]) == 3


def test_a_via_route_through_mexico_counts_as_a_failed_try(tomtom: Any) -> None:  # noqa: ANN401
    through_mexico = body(
        route(WEST, FAST_S * 1.2, legs=2, countries=(("USA", 0, 200), ("MEX", 200, 1002)))
    )
    fake = tomtom(ONE, left=through_mexico, right=EAST_VIA, left_retry=WEST_VIA)

    result = find()

    assert sorted(fake.asked) == ["alts", "left", "left_retry", "main", "right"]
    assert len(result["routes"]) == 3


def test_no_route_for_the_trip_itself_is_raised(tomtom: Any) -> None:  # noqa: ANN401
    no_route = httpx.Response(400, json=NO_ROUTE_BODY)
    tomtom(no_route, left=no_route, right=no_route)

    with pytest.raises(NoRouteFound):
        find()


def test_a_failed_via_call_is_ignored_when_its_route_is_not_needed(
    tomtom: Any,  # noqa: ANN401
) -> None:
    timeout = httpx.ReadTimeout("slow")
    tomtom(THREE, left=timeout, right=timeout)

    assert len(find()["routes"]) == 3


def test_a_failed_via_call_is_ignored_when_a_retry_fills_the_gap(
    tomtom: Any,  # noqa: ANN401
) -> None:
    fake = tomtom(ONE, left=httpx.ReadTimeout("slow"), right=EAST_VIA, left_retry=WEST_VIA)

    assert len(find()["routes"]) == 3
    assert "left_retry" in fake.asked


def test_a_side_whose_retry_answered_is_not_failing(tomtom: Any) -> None:  # noqa: ANN401
    # The left side failed once, then its retry found a route; the right side only finds
    # duplicates. Two routes really are all there is, so this is no error.
    fake = tomtom(
        ONE,
        left=httpx.Response(503),
        right=DUP,
        left_retry=WEST_VIA,
        right_retry=DUP,
    )

    result = find()

    assert sorted(set(fake.asked)) == ["alts", "left", "left_retry", "main", "right"]
    assert len(result["routes"]) == 2
    assert result["notice"] == {
        "code": "fewer_routes",
        "message": "Only 2 distinct routes exist between these places.",
    }


def test_the_retry_goes_to_the_side_that_errored_before_a_duplicate(
    tomtom: Any,  # noqa: ANN401
) -> None:
    # The mirror of the case above: the left side only found a duplicate, the right side
    # errored. Retrying left first would leave the right side's error standing.
    fake = tomtom(
        ONE,
        left=DUP,
        right=httpx.Response(503),
        left_retry=DUP,
        right_retry=EAST_VIA,
    )

    result = find()

    assert "right_retry" in fake.asked
    assert "left_retry" not in fake.asked
    assert len(result["routes"]) == 2
    assert result["notice"] == ONLY_2


def test_a_side_whose_retry_found_no_route_is_not_failing(tomtom: Any) -> None:  # noqa: ANN401
    no_route = httpx.Response(400, json=NO_ROUTE_BODY)
    tomtom(ONE, left=httpx.ReadTimeout("slow"), right=DUP, left_retry=no_route, right_retry=DUP)

    assert len(find()["routes"]) == 1


def test_a_failed_via_side_never_fails_a_search_that_has_a_route(
    tomtom: Any,  # noqa: ANN401
) -> None:
    failed = httpx.Response(503)
    fake = tomtom(ONE, left=failed, right=DUP, left_retry=failed, right_retry=DUP)

    result = find()

    # Route A is an answer; "only 1 exists" would be untrue, as the left side failed.
    assert "left_retry" in fake.asked
    assert durations(result) == [30_000]
    assert result["notice"] == {
        "code": "fewer_routes_in_time",
        "message": "Showing the 1 route found in time; more may exist.",
    }


def test_a_route_1_6x_slower_is_dropped_and_1_5x_is_kept(tomtom: Any) -> None:  # noqa: ANN401
    main = body(route(STRAIGHT, FAST_S), route(EAST, FAST_S * 1.5), route(WEST, FAST_S * 1.6))
    tomtom(main, left=DUP, right=DUP, left_retry=DUP, right_retry=DUP)

    assert durations(find()) == [FAST_S, FAST_S * 1.5]


@pytest.mark.parametrize(("shared", "kept"), [(0.91, 1), (0.89, 2)])
def test_routes_sharing_more_than_90_percent_are_one_route(
    tomtom: Any,  # noqa: ANN401
    shared: float,
    kept: int,
) -> None:
    main = body(route(STRAIGHT, FAST_S), route(detour(1 - shared), FAST_S * 1.01))
    tomtom(main, left=DUP, right=DUP, left_retry=DUP, right_retry=DUP)

    result = find()

    assert len(result["routes"]) == kept
    assert result["routes"][0]["duration_s"] == FAST_S  # the faster one stays


def candidate(coords: list[tuple[float, float]]) -> RouteCandidate:
    return RouteCandidate(coords, [0.0] * len(coords), 1.0, 0.0, (), cumulative_miles(coords))


def _candidate(coords: list[tuple[float, float]]) -> Any:  # noqa: ANN401
    return routes._Candidate(candidate(coords), routes.MAIN)


@pytest.mark.parametrize(("shared", "overlapping"), [(0.91, True), (0.89, False), (0.5, False)])
def test_routes_overlap_when_they_share_more_than_90_percent(
    shared: float, overlapping: bool
) -> None:
    straight, other = _candidate(STRAIGHT), _candidate(detour(1 - shared))

    assert routes.overlapping(straight, other) is overlapping
    assert routes.overlapping(other, straight) is overlapping


def test_a_route_lying_on_a_longer_one_overlaps_it() -> None:
    # Only 50% of the longer route lies on the shorter one, but all of the shorter does.
    assert routes.overlapping(_candidate(path(length_mi=1000.0)), _candidate(STRAIGHT))


def test_points_just_inside_and_outside_the_tolerance() -> None:
    one = [(LON, LAT0), (LON, LAT0 + 0.0001)]
    cos_lat = math.cos(math.radians(LAT0))
    near = [(lon + 0.099 / MILES_PER_DEGREE_LAT / cos_lat, lat) for lon, lat in one]
    far = [(lon + 0.101 / MILES_PER_DEGREE_LAT / cos_lat, lat) for lon, lat in one]

    assert routes.overlapping(_candidate(one), _candidate(near))
    assert not routes.overlapping(_candidate(one), _candidate(far))


@pytest.mark.parametrize(
    ("distance_mi", "first", "retry"),
    [
        (100, 40.0, 80.0),  # both floors: 20% is 20 mi, 25% is 25 mi
        (500, 100.0, 125.0),  # 20% and 25%
        (1_000, 200.0, 250.0),  # the first try's ceiling
        (2_000, 200.0, 300.0),  # both ceilings
    ],
)
def test_via_offsets_are_20_and_25_percent_with_their_own_clamps(
    distance_mi: float, first: float, retry: float
) -> None:
    destination = (LON, LAT0 + distance_mi / MILES_PER_DEGREE_LAT)

    assert routes.via_offsets_mi((LON, LAT0), destination) == pytest.approx(
        (first, retry), rel=1e-3
    )


def test_the_retry_is_further_out_at_every_distance() -> None:
    for distance_mi in range(2, 3_000, 7):
        destination = (LON, LAT0 + distance_mi / MILES_PER_DEGREE_LAT)
        first, retry = routes.via_offsets_mi((LON, LAT0), destination)
        assert retry >= 1.25 * first - 1e-9, distance_mi


# Far enough south that a 1,430 mi route due north still ends inside the lower 48 (49.39 N):
# routes that leave it are dropped as abroad.
WIGGLY_LAT0 = 25.0


def wiggly_route(length_mi: float, vertices: int) -> list[tuple[float, float]]:
    """A road that bends at several scales, with metre-scale jitter, like TomTom polylines.

    Real roads meander at many scales; a single sine would make every bend equally far from
    the chord, which is RDP's quadratic worst case and nothing like a road.
    """
    coords = []
    for i in range(vertices):
        mile = length_mi * i / (vertices - 1)
        lat = WIGGLY_LAT0 + mile / MILES_PER_DEGREE_LAT
        east = (
            20 * math.sin(mile / 97)
            + 4 * math.sin(mile / 23)
            + 0.3 * math.sin(mile / 2.1)
            + 0.003 * math.sin(i * 12.9898)
        )
        coords.append((LON + east / MILES_PER_DEGREE_LAT / math.cos(math.radians(lat)), lat))
    return coords


def test_a_1000_mi_route_is_simplified_to_at_most_4000_vertices(tomtom: Any) -> None:  # noqa: ANN401
    coords = wiggly_route(1000.0, 14_000)
    # Via-point answers are duplicates, so only the 1,000 mi route is returned.
    dup = body(route(coords, 60_000, legs=2))
    tomtom(body(route(coords, 60_000)), left=dup, right=dup, left_retry=dup, right_retry=dup)

    (simplified,) = find()["routes"]

    assert 2 < len(simplified["coordinates"]) <= 4_000
    assert simplified["coordinates"][0] == [round(c, 5) for c in coords[0]]
    assert simplified["coordinates"][-1] == [round(c, 5) for c in coords[-1]]
    assert simplified["cum_s"][-1] == simplified["duration_s"] == 60_000


def _shifted(coords: list[tuple[float, float]], east_deg: float) -> list[tuple[float, float]]:
    return [(lon + east_deg, lat) for lon, lat in coords]


@pytest.mark.perf
def test_a_denver_chicago_sized_answer_is_processed_in_under_1_5_s(
    tomtom: Any,  # noqa: ANN401
) -> None:
    # Sized like TomTom's live Denver -> Chicago answer (not committable): three main routes
    # of 14,318, 12,815 and 15,447 vertices, one a near-copy of another, so a via route of
    # 10,823 vertices fills the gap. Everything but the network is timed: JSON decoding,
    # parsing, overlap checks, simplification and the response body.
    fastest = wiggly_route(1015.0, 14_318)
    main = body(
        route(fastest, 50_000),
        route(_shifted(wiggly_route(1197.0, 12_815), 0.6), 62_000),
        route(_shifted(wiggly_route(1430.0, 15_447), 0.0005), 71_000),  # ~0.03 mi off: a copy
    )
    left = body(route(_shifted(wiggly_route(1100.0, 10_823), -0.6), 58_000, legs=2))
    right = body(route(fastest, 50_500, legs=2))
    tomtom(main, left=left, right=right, right_retry=right)

    # Best of 10 runs, as for route sampling (STORY-05): load only ever slows a run, while a
    # regression slows every run. Measured: about 0.3 s on CI; on the dev laptop the best of
    # 10 was 0.95-1.20 s idle and 0.99-1.07 s beside two full test runs, while single runs
    # reached 2.2 s (so a median failed). 1.5 s is 5x the CI time and 1.25x the slowest best
    # seen locally: a busy laptop passes, a 5x slowdown on CI fails, and our processing stays
    # under half of the 3 s NFR-P3 budget.
    runs = []
    for _ in range(10):
        start = time.perf_counter()
        assert len(find()["routes"]) == 3
        runs.append(time.perf_counter() - start)
    assert min(runs) < 1.5
