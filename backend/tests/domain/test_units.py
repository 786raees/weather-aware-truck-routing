import pytest

from truckwx.domain.units import (
    KILOGRAMS_PER_POUND,
    METERS_PER_MILE,
    POUNDS_PER_KILOGRAM,
    SECONDS_PER_DAY,
    SECONDS_PER_HOUR,
    SECONDS_PER_MINUTE,
)


def test_meters_to_miles() -> None:
    miles = 40_233.6 / METERS_PER_MILE
    assert miles == pytest.approx(25.0)


def test_pounds_to_kilograms() -> None:
    kilograms = 80_000 * KILOGRAMS_PER_POUND
    assert kilograms == pytest.approx(36_287.39, abs=0.01)


def test_kilogram_pound_round_trip() -> None:
    pounds = 42_000 * KILOGRAMS_PER_POUND * POUNDS_PER_KILOGRAM
    assert pounds == pytest.approx(42_000)


def test_time_units() -> None:
    assert SECONDS_PER_MINUTE == 60
    assert SECONDS_PER_HOUR == 3600
    assert SECONDS_PER_DAY == 86_400
