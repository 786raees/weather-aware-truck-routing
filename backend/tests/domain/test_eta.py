import math
from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests.domain.routes import straight_route
from truckwx.domain.eta import TimeProfile, eta_at, require_aware, seconds_at_mile
from truckwx.domain.sampling import sample_route
from truckwx.domain.thresholds import CHECKPOINT_INTERVALS_MI, DEFAULT_INTERVAL_MI
from truckwx.domain.units import SECONDS_PER_HOUR

DEPARTURE = datetime(2026, 12, 7, 14, 0, tzinfo=UTC)


def test_seconds_at_mile_interpolates_the_provider_profile() -> None:
    # Faster first leg (60 mph), slower second leg (30 mph): never an assumed constant speed.
    profile = TimeProfile(miles=[0.0, 10.0, 20.0], seconds=[0.0, 600.0, 1800.0])
    assert seconds_at_mile(profile, 0.0) == 0.0
    assert seconds_at_mile(profile, 5.0) == 300.0
    assert seconds_at_mile(profile, 15.0) == 1200.0
    assert seconds_at_mile(profile, 20.0) == 1800.0


def test_a_stop_at_one_vertex_counts_once_the_truck_reaches_it() -> None:
    profile = TimeProfile(miles=[0.0, 10.0, 10.0, 20.0], seconds=[0.0, 600.0, 900.0, 1500.0])
    assert seconds_at_mile(profile, 10.0) == 900.0


def test_seconds_at_mile_rejects_a_mile_off_the_route() -> None:
    profile = TimeProfile(miles=[0.0, 10.0], seconds=[0.0, 600.0])
    with pytest.raises(ValueError, match="outside"):
        seconds_at_mile(profile, 10.5)


@pytest.mark.parametrize(
    ("miles", "seconds", "message"),
    [
        ([0.0, 10.0, 20.0], [0.0, 600.0, 599.0], "seconds must be non-decreasing"),
        ([0.0, 10.0, 9.0], [0.0, 600.0, 700.0], "miles must be non-decreasing"),
        ([0.0, 10.0], [0.0, math.nan], "seconds must be finite"),
        ([0.0, math.inf], [0.0, 600.0], "miles must be finite"),
        ([0.0, 10.0], [0.0], "parallel"),
        ([0.0], [0.0], "parallel"),
        ([0.0, 10.0], [5.0, 600.0], "start at 0"),
    ],
)
def test_time_profile_validates_its_input(
    miles: list[float], seconds: list[float], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        TimeProfile(miles, seconds)


def test_decreasing_cum_s_fails_route_sampling() -> None:
    coords, cum_s = straight_route(100.0, vertices=5)
    cum_s[3] = cum_s[2] - 1
    with pytest.raises(ValueError, match="non-decreasing"):
        sample_route(coords, cum_s, 100.0, DEFAULT_INTERVAL_MI, DEPARTURE)


def test_eta_is_departure_plus_travel_time_in_the_departure_zone() -> None:
    central = timezone(timedelta(hours=-6))
    departure = datetime(2026, 12, 7, 8, 0, tzinfo=central)
    eta = eta_at(departure, 5400.0)
    assert eta == datetime(2026, 12, 7, 9, 30, tzinfo=central)
    assert eta.utcoffset() == timedelta(hours=-6)


@settings(deadline=None)  # wall-clock deadlines flake on loaded CI runners
@given(
    speeds=st.lists(st.floats(min_value=5, max_value=80), min_size=2, max_size=40),
    interval_mi=st.sampled_from(CHECKPOINT_INTERVALS_MI),
)
def test_etas_are_non_decreasing_and_end_at_arrival(speeds: list[float], interval_mi: int) -> None:
    # One vertex every 10 mi, each leg driven at its own speed.
    coords, _ = straight_route(10.0 * len(speeds), vertices=len(speeds) + 1)
    cum_s = [0.0]
    for mph in speeds:
        cum_s.append(cum_s[-1] + 10.0 / mph * SECONDS_PER_HOUR)
    duration_s = cum_s[-1]
    route = sample_route(coords, cum_s, 10.0 * len(speeds), interval_mi, DEPARTURE)
    etas = [c.eta for c in route.checkpoints]
    assert etas == sorted(etas)
    assert etas[0] == DEPARTURE
    assert abs(etas[-1] - (DEPARTURE + timedelta(seconds=duration_s))) <= timedelta(seconds=1)


def test_naive_datetimes_are_rejected() -> None:
    naive = datetime(2026, 12, 7, 14, 0)
    coords, cum_s = straight_route(100.0, vertices=5)
    with pytest.raises(ValueError, match="naive"):
        require_aware(naive)
    with pytest.raises(ValueError, match="naive"):
        eta_at(naive, 60.0)
    with pytest.raises(ValueError, match="naive"):
        sample_route(coords, cum_s, 100.0, DEFAULT_INTERVAL_MI, naive)


CHICAGO = ZoneInfo("America/Chicago")
DENVER = ZoneInfo("America/Denver")


@pytest.mark.parametrize(
    ("departure", "expected_utc", "expected_offset_h"),
    [
        # Spring forward: 02:00 local on 2026-03-08 does not exist; 6 h after 23:00 CST is
        # 11:00 UTC, which reads 06:00 CDT.
        (datetime(2026, 3, 7, 23, 0, tzinfo=CHICAGO), datetime(2026, 3, 8, 11, 0, tzinfo=UTC), -5),
        (datetime(2026, 3, 7, 23, 0, tzinfo=DENVER), datetime(2026, 3, 8, 12, 0, tzinfo=UTC), -6),
        # Fall back: 01:00-02:00 local happens twice on 2026-11-01.
        (
            datetime(2026, 10, 31, 23, 0, tzinfo=CHICAGO),
            datetime(2026, 11, 1, 10, 0, tzinfo=UTC),
            -6,
        ),
        (
            datetime(2026, 10, 31, 23, 0, tzinfo=DENVER),
            datetime(2026, 11, 1, 11, 0, tzinfo=UTC),
            -7,
        ),
    ],
)
def test_eta_counts_elapsed_time_across_a_dst_change(
    departure: datetime, expected_utc: datetime, expected_offset_h: int
) -> None:
    eta = eta_at(departure, 6 * SECONDS_PER_HOUR)
    assert eta.astimezone(UTC) == expected_utc
    assert eta.tzinfo is departure.tzinfo
    assert eta.utcoffset() == timedelta(hours=expected_offset_h)


@pytest.mark.parametrize("zone", [CHICAGO, DENVER])
@pytest.mark.parametrize("day", [datetime(2026, 3, 7, 20, 0), datetime(2026, 10, 31, 20, 0)])
def test_route_etas_across_dst_end_at_arrival(zone: ZoneInfo, day: datetime) -> None:
    departure = day.replace(tzinfo=zone)
    coords, cum_s = straight_route(612.0, vertices=200)
    route = sample_route(coords, cum_s, 612.0, DEFAULT_INTERVAL_MI, departure)
    instants = [c.eta.astimezone(UTC) for c in route.checkpoints]
    start_utc = departure.astimezone(UTC)
    assert instants == sorted(instants)
    for checkpoint, instant in zip(route.checkpoints, instants, strict=True):
        expected = start_utc + timedelta(seconds=checkpoint.mile / 60.0 * SECONDS_PER_HOUR)
        assert abs(instant - expected) <= timedelta(seconds=1)
    assert abs(instants[-1] - (start_utc + timedelta(seconds=cum_s[-1]))) <= timedelta(seconds=1)
