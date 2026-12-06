from collections.abc import Iterator

import pytest
from django.test import override_settings
from freezegun import freeze_time
from freezegun.api import FrozenDateTimeFactory

from truckwx.services import quota
from truckwx.services.quota import CHECKPOINT_THRESHOLD, HEATMAP_THRESHOLD, reserve

START = "2026-12-06 12:00:00"


@pytest.fixture
def frozen() -> Iterator[FrozenDateTimeFactory]:
    with freeze_time(START) as frozen:
        yield frozen


def spend_minute(calls: int) -> None:
    assert reserve(calls, 1.0)


def test_limits_and_thresholds() -> None:
    assert quota.WINDOWS == {"m": (60, 600), "h": (3600, 5_000), "d": (86_400, 10_000)}
    assert CHECKPOINT_THRESHOLD == 0.9
    assert HEATMAP_THRESHOLD == 0.7


def test_checkpoint_chunk_refused_past_the_10_percent_margin(
    frozen: FrozenDateTimeFactory,
) -> None:
    spend_minute(530)
    assert not reserve(100, CHECKPOINT_THRESHOLD)  # 630 > 540


def test_heatmap_refused_at_70_percent_while_checkpoints_still_pass(
    frozen: FrozenDateTimeFactory,
) -> None:
    spend_minute(530)
    assert not reserve(10, HEATMAP_THRESHOLD)  # 540 > 420
    assert reserve(10, CHECKPOINT_THRESHOLD)  # 540 is the limit, not over it
    assert not reserve(1, CHECKPOINT_THRESHOLD)


def test_a_refused_chunk_spends_nothing(frozen: FrozenDateTimeFactory) -> None:
    spend_minute(500)
    assert not reserve(100, CHECKPOINT_THRESHOLD)
    assert reserve(40, CHECKPOINT_THRESHOLD)


def test_minute_window_resets_but_hour_window_keeps_counting(
    frozen: FrozenDateTimeFactory,
) -> None:
    for _ in range(8):  # 8 minutes x 540 = 4,320 calls this hour
        assert reserve(540, CHECKPOINT_THRESHOLD)
        frozen.tick(60)
    assert reserve(180, CHECKPOINT_THRESHOLD)  # 4,500 = 90% of 5,000
    frozen.tick(60)
    assert not reserve(1, CHECKPOINT_THRESHOLD)
    frozen.tick(3600)
    assert reserve(540, CHECKPOINT_THRESHOLD)


def test_day_window_caps_after_9000_calls(frozen: FrozenDateTimeFactory) -> None:
    for _ in range(2):  # 2 hours x 4,500
        for _ in range(9):
            assert reserve(500, CHECKPOINT_THRESHOLD)
            frozen.tick(60)
        frozen.tick(3600)
    assert not reserve(1, CHECKPOINT_THRESHOLD)
    frozen.tick(86_400)
    assert reserve(1, CHECKPOINT_THRESHOLD)


def test_paid_key_has_no_window_caps(frozen: FrozenDateTimeFactory) -> None:
    with override_settings(OPEN_METEO_API_KEY="x"):
        assert reserve(10_000, HEATMAP_THRESHOLD)
