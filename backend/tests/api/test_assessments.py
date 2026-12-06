"""`POST /api/v1/assessments` (ARCHITECTURE §3.4), end to end on mocked upstreams."""

import json
import statistics
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx
from django.core.cache import cache
from django.test import Client
from pytest_django.fixtures import Settings

from tests.api.error_shape import assert_error
from tests.api.scenarios import (
    DALLAS_DENVER,
    INTERVAL_MI,
    NOW,
    SCENARIOS,
    Scenario,
    Zone,
    location,
    mocked_upstreams,
)
from tests.clients.open_meteo_data import form
from tests.domain.explain_text import (
    AVG_REASON,
    COVERAGE_REASON,
    DURATION_REASON,
    LEVELS,
    MILES_REASON,
    NO_FORECAST_REASON,
    NUMBERLESS_REASON,
    minutes,
    num,
)
from tests.services.test_assessment import SlowClock
from truckwx.api import views
from truckwx.api.parsers import MAX_BODY_BYTES
from truckwx.api.throttling import ScoringThrottle
from truckwx.domain.explain import WITHHELD_HEADLINE
from truckwx.domain.sampling import mile_marks
from truckwx.domain.summary import round_minutes
from truckwx.services.deadline import Deadline
from truckwx.services.weather import cache_key

PATH = "/api/v1/assessments"
# The partial-data trip with all its recorded weather: Denver -> Kansas City, Mountain time.
DENVER_KANSAS_CITY_CLEAR = replace(SCENARIOS["partial"], zones=())


@pytest.fixture(autouse=True)
def _frozen_now(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("django.utils.timezone.now", lambda: NOW)


@pytest.fixture(autouse=True)
def _upstreams(settings: Settings) -> None:
    settings.TOMTOM_API_KEY = "test-tomtom-key-never-shown"
    settings.TOMTOM_BASE_URL = "https://api.tomtom.com"
    settings.OPEN_METEO_API_KEY = ""
    settings.OPEN_METEO_BASE_URL = "https://api.open-meteo.com"


def route_set(client: Client, scenario: Scenario) -> list[dict[str, Any]]:
    """The routes `/routes` returns for the scenario, as the browser holds them."""
    with mocked_upstreams(scenario):
        response = client.post("/api/v1/routes", scenario.routes_request(), "application/json")
    assert response.status_code == 200, response.content
    return response.json()["routes"]


def post(client: Client, body: dict[str, Any]) -> Any:  # noqa: ANN401 - the test response
    return client.post(PATH, body, content_type="application/json")


def assessed(client: Client, scenario: Scenario, **changes: Any) -> Any:  # noqa: ANN401
    routes = route_set(client, scenario)
    with mocked_upstreams(scenario):
        response = post(client, scenario.assessments_request(routes, **changes))
    assert response.status_code == 200, response.content
    return response.json()


def instants(body: dict[str, Any]) -> list[str]:
    found = [body["basis"]["departure_at"]]
    for route in body["routes"]:
        summary = route["summary"]
        found += [summary["departure_at"], summary["arrival_at"]]
        found += [summary["worst"]["at"]] if summary["worst"] else []
        for stretch in summary["no_travel_stretches"]:
            found += [stretch["first_eta"], stretch["last_eta"]]
        for c in route["checkpoints"]:
            found += [c["eta"], c["forecast_hour"]["start"], c["forecast_hour"]["end"]]
    return found


# --- AC 1: checkpoints, ETAs and the trip zone.


def test_checkpoints_run_from_departure_to_arrival_in_the_trip_zone(client: Client) -> None:
    body = assessed(client, SCENARIOS["reference"])

    for route in body["routes"]:
        summary, checkpoints = route["summary"], route["checkpoints"]
        assert len(checkpoints) == len(mile_marks(summary["length_mi"], INTERVAL_MI))
        etas = [datetime.fromisoformat(c["eta"]) for c in checkpoints]
        assert etas == sorted(etas)
        assert checkpoints[0]["eta"] == summary["departure_at"] == "2026-12-08T08:00:00-06:00"
        assert checkpoints[-1]["eta"] == summary["arrival_at"]
        assert etas[-1] - etas[0] == timedelta(seconds=summary["duration_s"])
    assert all(t.endswith("-06:00") for t in instants(body))


def test_a_route_of_just_over_600_mi_has_26_checkpoints(client: Client) -> None:
    body = assessed(client, DENVER_KANSAS_CITY_CLEAR)

    route = body["routes"][0]
    assert 600 < route["summary"]["length_mi"] <= 625
    assert len(route["checkpoints"]) == 26
    assert route["checkpoints"][-1]["mile"] == route["summary"]["length_mi"]
    # Denver is the origin: Mountain time, standard in December.
    assert all(t.endswith("-07:00") for t in instants(body))


def test_the_response_has_the_contract_shape(client: Client) -> None:
    body = assessed(client, SCENARIOS["reference"])

    assert set(body) == {
        "basis",
        "routes",
        "recommendation",
        "explanation",
        "partial_data",
        "attribution",
    }
    assert body["basis"] == {
        "interval_mi": INTERVAL_MI,
        "load_lb": 42_000,
        "departure_at": "2026-12-08T08:00:00-06:00",
        "timezone": "America/Chicago",
        "scenario": None,
    }
    route = body["routes"][0]
    assert set(route) == {"id", "summary", "checkpoints"}
    assert set(route["summary"]) == {
        "length_mi",
        "duration_s",
        "departure_at",
        "arrival_at",
        "miles_by_level",
        "avg_risk",
        "coverage",
        "worst",
        "no_travel_stretches",
        "badges",
    }
    assert list(route["summary"]["miles_by_level"]) == [
        "NO_TRAVEL",
        "SEVERE",
        "HIGH",
        "MODERATE",
        "LOW",
        "UNKNOWN",
    ]
    assert set(route["checkpoints"][0]) == {
        "index",
        "mile",
        "attributed_mi",
        "lat",
        "lon",
        "eta",
        "level",
        "forecast_hour",
        "weather",
        "levels",
        "drivers",
        "driver_text",
        "unknown_reason",
    }
    assert set(body["recommendation"]) == {
        "state",
        "route_id",
        "ranking",
        "low_confidence",
        "deciding",
    }
    assert body["attribution"] == "Weather data by Open-Meteo.com (CC BY 4.0)"


def test_miles_by_level_add_up_to_the_route_length(client: Client) -> None:
    body = assessed(client, SCENARIOS["reference"])

    for route in body["routes"]:
        summary = route["summary"]
        assert sum(summary["miles_by_level"].values()) == pytest.approx(summary["length_mi"])
        assert sum(c["attributed_mi"] for c in route["checkpoints"]) == pytest.approx(
            summary["length_mi"]
        )


# --- AC 2: the load rule.

GALE_NEAR_AMARILLO = Scenario(DALLAS_DENVER, (Zone(35.0, 35.2, -101.7, -101.5, wind_mph=47.0),))


@pytest.mark.parametrize(
    ("load_lb", "level", "text"),
    [
        (42_000, "NO_TRAVEL", "Wind 47 mph with 42,000 lb load → No Travel (load rule)"),
        (20_000, "SEVERE", "Wind 47 mph → Severe"),
    ],
)
def test_a_47_mph_checkpoint_is_no_travel_only_with_a_heavy_load(
    client: Client, load_lb: int, level: str, text: str
) -> None:
    body = assessed(client, GALE_NEAR_AMARILLO, load_lb=load_lb)

    (checkpoint,) = [
        c for c in body["routes"][0]["checkpoints"] if c["weather"]["wind_mph"] == 47.0
    ]
    assert checkpoint["level"] == level
    assert checkpoint["drivers"][0] == {
        "variable": "wind",
        "value": 47.0,
        "unit": "mph",
        "level": level,
        "load_rule": load_lb == 42_000,
    }
    assert checkpoint["driver_text"] == text


# --- AC 3: re-scoring calls no routing and, for a new load, no weather.


def test_rescoring_never_calls_routing_and_a_load_change_no_weather(client: Client) -> None:
    scenario = SCENARIOS["reference"]
    routes = route_set(client, scenario)
    with mocked_upstreams(scenario) as upstream:
        assert post(client, scenario.assessments_request(routes)).status_code == 200
        first_weather_calls = upstream["open_meteo"].call_count
        assert first_weather_calls > 0

        lighter = post(client, scenario.assessments_request(routes, load_lb=20_000))
        assert upstream["open_meteo"].call_count == first_weather_calls

        finer = post(client, scenario.assessments_request(routes, interval_mi=10))
        assert upstream["tomtom"].call_count == 0
    assert lighter.status_code == finer.status_code == 200
    assert [len(r["checkpoints"]) for r in finer.json()["routes"]] == [
        len(mile_marks(r["length_mi"], 10)) for r in routes
    ]
    # The same routes: only the interval and load moved.
    assert [r["summary"]["length_mi"] for r in finer.json()["routes"]] == [
        r["length_mi"] for r in routes
    ]


# --- AC 4: validation.


def at(delta: timedelta) -> str:
    return (NOW + delta).astimezone(ZoneInfo("America/Chicago")).isoformat()


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"departure_at": at(timedelta(hours=49))}, "departure_at"),
        ({"departure_at": at(timedelta(hours=48, seconds=1))}, "departure_at"),
        ({"departure_at": at(-timedelta(minutes=20))}, "departure_at"),
        ({"departure_at": "2026-12-08T08:00:00"}, "departure_at"),  # naive
        ({"departure_at": "tomorrow at eight"}, "departure_at"),
        ({"departure_at": 1796738400}, "departure_at"),
        ({"load_lb": 80_001}, "load_lb"),
        ({"load_lb": -1}, "load_lb"),
        ({"load_lb": 4.5}, "load_lb"),
        ({"load_lb": "42000"}, "load_lb"),
        ({"load_lb": True}, "load_lb"),
        ({"load_lb": None}, "load_lb"),
        ({"interval_mi": 30}, "interval_mi"),
        ({"interval_mi": str(INTERVAL_MI)}, "interval_mi"),
        ({"timezone": "Mars/Olympus_Mons"}, "timezone"),
        ({"timezone": "america/chicago"}, "timezone"),
        ({"timezone": "../../etc/passwd"}, "timezone"),
        # Lower-48 origins are all in America/ zones (A-08, A-12).
        ({"timezone": "UTC"}, "timezone"),
        ({"timezone": "Etc/GMT+5"}, "timezone"),
        ({"timezone": "Factory"}, "timezone"),
        ({"timezone": "Pacific/Honolulu"}, "timezone"),
        ({"scenario": "winter_storm"}, "scenario"),
    ],
)
def test_invalid_input_is_a_field_error(
    client: Client, change: dict[str, Any], field: str
) -> None:
    scenario = SCENARIOS["reference"]
    body = scenario.assessments_request(route_set(client, scenario), **change)

    error = assert_error(post(client, body), 400, "invalid_input")

    assert set(error["details"]["fields"]) == {field}


@pytest.mark.parametrize(
    "change",
    [
        {"departure_at": at(timedelta(hours=48))},
        {"departure_at": at(-timedelta(minutes=15))},
        {"departure_at": (NOW + timedelta(hours=1)).isoformat().replace("+00:00", "Z")},
        {"load_lb": 0},
        {"load_lb": 80_000},
        {"interval_mi": 50},
        {"timezone": "America/Denver"},
    ],
)
def test_the_edges_of_the_allowed_ranges_are_accepted(
    client: Client, change: dict[str, Any]
) -> None:
    body = assessed(client, SCENARIOS["reference"], **change)

    # Always shown in the trip zone: Central, or Mountain when that is the zone sent.
    offset = "-07:00" if change.get("timezone") == "America/Denver" else "-06:00"
    assert body["basis"]["departure_at"].endswith(offset)


def test_a_route_set_that_goes_back_in_time_is_refused(client: Client) -> None:
    scenario = SCENARIOS["reference"]
    routes = route_set(client, scenario)
    routes[1]["cum_s"][6] = routes[1]["cum_s"][5] - 1

    error = assert_error(post(client, scenario.assessments_request(routes)), 400, "invalid_input")

    assert error["details"]["fields"]["routes"] == {
        "1": {"cum_s": ["Must start at 0 and never decrease."]}
    }


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (lambda routes: routes[::-1], "Routes must be A, B, C in order, as sent."),
        (lambda routes: routes[1:], "Routes must be A, B, C in order, as sent."),
    ],
)
def test_routes_must_keep_their_labels_in_order(
    client: Client,
    edit: Callable[[list[dict[str, Any]]], list[dict[str, Any]]],
    message: str,
) -> None:
    scenario = SCENARIOS["reference"]
    body = scenario.assessments_request(edit(route_set(client, scenario)))

    error = assert_error(post(client, body), 400, "invalid_input")

    assert error["details"]["fields"]["routes"] == [message]


def test_a_route_of_one_point_is_refused(client: Client) -> None:
    point = [-96.79, 32.77]
    route = {
        "id": "A",
        "roads": [],
        "length_mi": 1.0,
        "duration_s": 60,
        "coordinates": [point, point],
        "cum_s": [0, 60],
    }
    body = SCENARIOS["reference"].assessments_request([route])

    error = assert_error(post(client, body), 400, "invalid_input")

    assert error["details"]["fields"]["routes"] == ["Route A has no length."]


def test_a_body_over_2_mb_is_refused_before_it_is_parsed(client: Client) -> None:
    # DRF would parse any size; our parser answers 413 from Content-Length (api/parsers.py).
    data = json.dumps({"routes": []}) + " " * MAX_BODY_BYTES

    response = client.post(PATH, data, content_type="application/json")

    assert_error(response, 413, "body_too_large")


# --- Missing or invalid forecast values are never shown as numbers.


def hourly_edit(name: str, value: Callable[[int, Any], Any]) -> Callable[[dict[str, Any]], None]:
    def edit(hourly: dict[str, Any]) -> None:
        hourly[name] = [value(i, v) for i, v in enumerate(hourly[name])]

    return edit


@pytest.mark.parametrize(
    ("edit", "field", "variable"),
    [
        # Every slot reads two wind hours; one missing leaves only a lower bound below 55 mph.
        (hourly_edit("wind_speed_10m", lambda i, v: None if i % 2 else v), "wind_mph", "wind"),
        (hourly_edit("rain", lambda i, v: -0.5), "rain_in_hr", "rain"),
        (hourly_edit("wind_gusts_10m", lambda i, v: -5.0), "gust_mph", None),
    ],
)
def test_a_missing_or_invalid_value_is_shown_as_null(
    client: Client,
    edit: Callable[[dict[str, Any]], None],
    field: str,
    variable: str | None,
) -> None:
    scenario = DENVER_KANSAS_CITY_CLEAR
    routes = route_set(client, scenario)

    def answer(request: httpx.Request) -> httpx.Response:
        fields = form(request)
        points = zip(fields["latitude"].split(","), fields["longitude"].split(","), strict=True)
        answers = [location(float(lat), float(lon), ()) for lat, lon in points]
        for one in answers:
            edit(one["hourly"])
        return httpx.Response(200, json=answers if len(answers) > 1 else answers[0])

    with mocked_upstreams(scenario) as upstream:
        upstream["open_meteo"].side_effect = answer
        body = post(client, scenario.assessments_request(routes)).json()

    checkpoints = [c for route in body["routes"] for c in route["checkpoints"]]
    assert {c["weather"][field] for c in checkpoints} == {None}
    for c in checkpoints:
        assert None not in (d["value"] for d in c["drivers"])  # the text quotes these values
        if variable:
            assert c["levels"][variable] == c["level"] == "UNKNOWN"
            assert c["driver_text"] == "Forecast unavailable"


# --- A route set short of 3 is scored whatever its notice (STORY-08).


def test_two_routes_found_in_time_are_assessed_like_any_other(client: Client) -> None:
    scenario = SCENARIOS["fewer_routes_in_time"]
    with mocked_upstreams(scenario):
        found = client.post("/api/v1/routes", scenario.routes_request(), "application/json")
    assert found.json()["notice"]["code"] == "fewer_routes_in_time"

    body = assessed(client, scenario)

    assert [r["id"] for r in body["routes"]] == ["A", "B"]
    assert body["recommendation"]["route_id"] in {"A", "B"}


# --- The endpoint shares the scoring limit with /heatmap (NFR-R4).


def test_assessments_are_throttled_with_the_scoring_scope(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        ScoringThrottle, "THROTTLE_RATES", {**ScoringThrottle.THROTTLE_RATES, "scoring": "1/10m"}
    )

    assert_error(post(client, {}), 400, "invalid_input")  # the first request is let through
    response = post(client, {})

    error = assert_error(response, 429, "rate_limited")
    assert response["Retry-After"] == str(error["details"]["retry_after_s"])


# --- AC 5 and 6: weather failures make UNKNOWN checkpoints, never a failed request.


def test_a_failed_chunk_gives_three_unknown_checkpoints_of_26(client: Client) -> None:
    scenario = DENVER_KANSAS_CITY_CLEAR
    routes = route_set(client, scenario)
    with mocked_upstreams(scenario) as upstream:
        warm = post(client, scenario.assessments_request(routes)).json()
        missing = warm["routes"][0]["checkpoints"][6:9]
        cache.delete_many([cache_key(c["lat"], c["lon"]) for c in missing])
        upstream["open_meteo"].mock(return_value=httpx.Response(503))

        body = post(client, scenario.assessments_request(routes)).json()

    route = body["routes"][0]
    assert len(route["checkpoints"]) == 26
    unknown = [c for c in route["checkpoints"] if c["level"] == "UNKNOWN"]
    assert [c["index"] for c in unknown] == [6, 7, 8]
    assert {c["unknown_reason"] for c in unknown} == {"forecast_unavailable"}
    assert {c["driver_text"] for c in unknown} == {"Forecast unavailable"}
    assert body["partial_data"] == {
        "unknown_checkpoints": 3,
        "unknown_mi": sum(c["attributed_mi"] for c in unknown),
    }
    assert route["summary"]["miles_by_level"]["UNKNOWN"] == 75.0


def test_no_weather_at_all_withholds_the_recommendation(client: Client) -> None:
    body = assessed(client, SCENARIOS["withheld"])

    assert {c["level"] for r in body["routes"] for c in r["checkpoints"]} == {"UNKNOWN"}
    assert body["recommendation"]["state"] == "WITHHELD"
    assert body["recommendation"]["route_id"] is None
    assert body["explanation"]["headline"] == WITHHELD_HEADLINE
    assert body["explanation"]["reasons"] == []
    assert all(r["summary"]["badges"] == [] for r in body["routes"])
    assert all(r["summary"]["avg_risk"] is None for r in body["routes"])
    assert all(r["summary"]["worst"] is None for r in body["routes"])
    assert body["partial_data"]["unknown_checkpoints"] == sum(
        len(r["checkpoints"]) for r in body["routes"]
    )


# --- AC 7 and 8: No Travel everywhere, and low confidence.


def test_when_every_route_crosses_no_travel_wind_none_is_recommended(client: Client) -> None:
    body = assessed(client, SCENARIOS["all_no_travel"])

    assert body["recommendation"]["state"] == "LEAST_RISK"
    assert body["explanation"]["headline"].startswith(
        "No route is safe to drive at this departure time."
    )
    winner = body["recommendation"]["route_id"]
    for route in body["routes"]:
        summary = route["summary"]
        assert "NO_TRAVEL" in summary["badges"]
        assert "RECOMMENDED" not in summary["badges"]
        assert ("LEAST_RISK" in summary["badges"]) == (route["id"] == winner)
        assert summary["no_travel_stretches"]
        for stretch in summary["no_travel_stretches"]:
            assert stretch["start_mi"] < stretch["end_mi"] <= summary["length_mi"]
            assert stretch["first_eta"] <= stretch["last_eta"]
            assert stretch["causes"] == ["wind"]
            assert stretch["load_rule"] is False  # 58 mph is No Travel for any load


def test_a_load_rule_no_travel_stretch_says_so(client: Client) -> None:
    body = assessed(client, GALE_NEAR_AMARILLO)

    (stretch,) = body["routes"][0]["summary"]["no_travel_stretches"]
    assert stretch["causes"] == ["wind"]
    assert stretch["load_rule"] is True


def test_a_winner_with_18_percent_unknown_is_low_confidence(client: Client) -> None:
    body = assessed(client, SCENARIOS["low_confidence"])

    recommendation = body["recommendation"]
    assert recommendation["low_confidence"] is True
    by_id = {r["id"]: r["summary"] for r in body["routes"]}
    winner = by_id[recommendation["route_id"]]
    assert winner["miles_by_level"]["UNKNOWN"] / winner["length_mi"] == pytest.approx(
        0.18, abs=0.005
    )
    (coverage,) = [r for r in body["explanation"]["reasons"] if COVERAGE_REASON.fullmatch(r)]
    m = COVERAGE_REASON.fullmatch(coverage)
    assert m is not None
    assert m["w"] == recommendation["route_id"]
    for label, pct in ((m["w"], m["wp"]), (m["o"], m["op"])):
        assert float(pct) == pytest.approx(100 - 100 * by_id[label]["coverage"])
    assert m["wp"] == "17.9"
    assert m["op"] == "0"


# --- AC 9: every number in the explanation is a number the summaries show.


def shown_time(eta: str, tz: ZoneInfo) -> str:
    local = datetime.fromisoformat(eta).astimezone(tz)
    meridiem = "AM" if local.hour < 12 else "PM"
    return f"{local:%a} {local.hour % 12 or 12}:{local:%M} {meridiem} {local:%Z}"


def shown_cause(checkpoint: dict[str, Any]) -> str:
    drivers = checkpoint["drivers"]
    # A load rule raised the level only when the escalated wind alone sets it (FR-10).
    raised = len(drivers) == 1 and drivers[0]["load_rule"]
    return " and ".join(d["variable"] for d in drivers) + (" with the load rule" if raised else "")


def check_place(
    m: Any,  # noqa: ANN401 - a regex match
    checkpoint: dict[str, Any],
    tz: ZoneInfo,
) -> None:
    assert num(m["mile"]) == checkpoint["mile"]
    assert m["time"] == shown_time(checkpoint["eta"], tz)
    assert m["cause"] == shown_cause(checkpoint)


def check_trade_off(m: Any, won: dict[str, Any], lost: dict[str, Any]) -> None:  # noqa: ANN401
    won_min, lost_min = round_minutes(won["duration_s"]), round_minutes(lost["duration_s"])
    if m["tw"]:
        assert minutes(m, "lg") == won_min - lost_min > 0
    elif m["fw"]:
        assert minutes(m, "fa") == lost_min - won_min > 0
    else:
        assert minutes(m, "bo") == won_min == lost_min


@pytest.mark.parametrize(
    "name",
    [
        "reference",
        "all_no_travel",
        "partial",
        "fewer_routes",
        "fewer_routes_in_time",
        "low_confidence",
    ],
)
def test_every_number_in_the_explanation_is_a_shown_summary_value(
    client: Client, name: str
) -> None:
    body = assessed(client, SCENARIOS[name])
    tz = ZoneInfo(body["basis"]["timezone"])
    routes = {r["id"]: r for r in body["routes"]}
    winner = routes[body["recommendation"]["route_id"]]["summary"]
    explanation = body["explanation"]
    assert not any(ch.isdigit() for ch in explanation["headline"])
    for reason in explanation["reasons"]:
        if m := MILES_REASON.fullmatch(reason):
            level = LEVELS[m["level"]].name
            lost = routes[m["lo"]]
            assert routes[m["w"]]["summary"] is winner
            assert num(m["lost"]) == lost["summary"]["miles_by_level"][level]
            assert num(m["won"]) == winner["miles_by_level"][level]
            first = next(c for c in lost["checkpoints"] if c["level"] == level)
            check_place(m, first, tz)
            check_trade_off(m, winner, lost["summary"])
        elif m := AVG_REASON.fullmatch(reason):
            lost = routes[m["lo"]]
            assert (num(m["lost"]), num(m["won"])) == (
                lost["summary"]["avg_risk"],
                winner["avg_risk"],
            )
            worst = lost["summary"]["worst"]
            assert LEVELS[m["level"]].name == worst["level"]
            first = next(c for c in lost["checkpoints"] if c["eta"] == worst["at"])
            check_place(m, first, tz)
            check_trade_off(m, winner, lost["summary"])
        elif m := NO_FORECAST_REASON.fullmatch(reason):
            assert routes[m["lo"]]["summary"]["avg_risk"] is None
            check_trade_off(m, winner, routes[m["lo"]]["summary"])
        elif m := DURATION_REASON.fullmatch(reason):
            lost = routes[m["lo"]]["summary"]
            assert minutes(m, "dr") == round_minutes(lost["duration_s"]) - round_minutes(
                winner["duration_s"]
            )
        elif m := COVERAGE_REASON.fullmatch(reason):
            for label, pct in ((m["w"], m["wp"]), (m["o"], m["op"])):
                coverage = routes[label]["summary"]["coverage"]
                assert float(pct) == round(100 - 100 * coverage, 1)
        else:
            assert NUMBERLESS_REASON.fullmatch(reason), reason
    basis = body["basis"]
    assert explanation["basis"] == (
        f"Based on {basis['interval_mi']}-mi checkpoints and a {basis['load_lb']:,} lb load."
    )


# --- AC 10: the search deadline.


def test_a_search_past_the_deadline_answers_504(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    scenario = SCENARIOS["reference"]
    routes = route_set(client, scenario)
    clock = SlowClock()
    monkeypatch.setattr(views, "Deadline", lambda: Deadline(clock=clock))

    with respx.mock() as upstream:
        upstream.post("https://api.open-meteo.com/v1/forecast").mock(side_effect=clock.stall)
        response = post(client, scenario.assessments_request(routes))

    error = assert_error(response, 504, "search_deadline_exceeded")
    assert error["message"] == "The search took too long. Try again."


# --- AC 12: a warm re-score is fast (NFR-P4 warm, assessments part).


@pytest.mark.perf
def test_a_warm_reference_request_takes_under_300_ms(client: Client) -> None:
    scenario = SCENARIOS["reference"]
    routes = route_set(client, scenario)
    body = scenario.assessments_request(routes)
    with mocked_upstreams(scenario) as upstream:
        assert post(client, body).status_code == 200  # warms the weather cache
        upstream["open_meteo"].mock(side_effect=AssertionError("must be served from cache"))
        times = []
        for _ in range(5):
            started = time.perf_counter()
            assert post(client, body).status_code == 200
            times.append(time.perf_counter() - started)

    assert statistics.median(times) < 0.3, times
