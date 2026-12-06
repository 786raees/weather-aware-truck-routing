import zoneinfo
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest


@pytest.fixture
def no_system_zoneinfo() -> Iterator[None]:
    """Hide the OS zone files, as on a host without them (e.g. a Vercel function)."""
    zoneinfo.reset_tzpath(to=[])
    yield
    zoneinfo.reset_tzpath()


@pytest.mark.usefixtures("no_system_zoneinfo")
@pytest.mark.parametrize(
    ("zone", "winter_offset_h"),
    [("America/Chicago", -6), ("America/Denver", -7), ("America/Phoenix", -7)],
)
def test_iana_zones_load_from_the_tzdata_package(zone: str, winter_offset_h: int) -> None:
    january = datetime(2026, 1, 15, 12, tzinfo=UTC)

    offset = january.astimezone(zoneinfo.ZoneInfo.no_cache(zone)).utcoffset()

    assert offset == timedelta(hours=winter_offset_h)
