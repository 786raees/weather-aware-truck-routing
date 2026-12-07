import math
from collections.abc import Iterator

import pytest
from django.test import override_settings
from freezegun import freeze_time
from freezegun.api import FrozenDateTimeFactory

from truckwx.clients.http import RETRY_AFTER_CAP_S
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


# --- How long a refused caller waits (the heatmap's Retry-After, ARCHITECTURE §4.1).


def test_a_full_minute_waits_for_the_next_minute(frozen: FrozenDateTimeFactory) -> None:
    spend_minute(450)
    frozen.tick(18)

    assert quota.wait_s(100, HEATMAP_THRESHOLD) == 42


def test_a_full_hour_waits_for_the_next_hour(frozen: FrozenDateTimeFactory) -> None:
    for _ in range(9):  # 4,320 calls this hour, none in the current minute
        spend_minute(480)
        frozen.tick(60)
    frozen.tick(30)

    assert quota.wait_s(100, HEATMAP_THRESHOLD) == 3600 - 9 * 60 - 30


def test_a_full_day_waits_for_the_next_day(frozen: FrozenDateTimeFactory) -> None:
    for _ in range(2):  # 2 hours x 4,500 calls, then 1,000 more after 18:00
        for _ in range(9):
            spend_minute(500)
            frozen.tick(60)
        frozen.tick(3600)
    frozen.move_to("2026-12-06 18:00:00")
    spend_minute(500)

    # The UTC day ends at 24:00, 6 h away; a wait is capped at an hour, as a 503's is.
    assert quota.wait_s(100, HEATMAP_THRESHOLD) == RETRY_AFTER_CAP_S == 3600


def test_without_a_full_window_the_wait_is_the_rest_of_the_minute(
    frozen: FrozenDateTimeFactory,
) -> None:
    frozen.tick(50)  # an upstream 429 with our own windows nearly empty

    assert quota.wait_s(100, HEATMAP_THRESHOLD) == 10
    with override_settings(OPEN_METEO_API_KEY="x"):
        spend_minute(600)
        assert quota.wait_s(100, HEATMAP_THRESHOLD) == 10


# --- Room held back for a search's checkpoints (ADR-07).


def test_held_back_calls_stay_free_under_the_checkpoint_share(
    frozen: FrozenDateTimeFactory,
) -> None:
    spend_minute(200)

    assert not reserve(150, HEATMAP_THRESHOLD, held_back=200)  # 200 + 150 + 200 > 540
    assert reserve(140, HEATMAP_THRESHOLD, held_back=200)  # 540 exactly
    assert reserve(200, CHECKPOINT_THRESHOLD)  # the held-back checkpoints still fit


def test_room_is_the_smaller_of_the_share_and_what_the_checkpoints_leave(
    frozen: FrozenDateTimeFactory,
) -> None:
    spend_minute(100)

    assert quota.room(HEATMAP_THRESHOLD) == {"m": 320, "h": 3400, "d": 6900}
    assert quota.room(HEATMAP_THRESHOLD, held_back=300) == {"m": 140, "h": 3400, "d": 6900}
    spend_minute(400)
    assert quota.room(HEATMAP_THRESHOLD)["m"] == 0  # 500 spent: past the 420 share


def test_a_paid_key_has_unlimited_room(frozen: FrozenDateTimeFactory) -> None:
    with override_settings(OPEN_METEO_API_KEY="x"):
        assert set(quota.room(HEATMAP_THRESHOLD, held_back=10_000).values()) == {math.inf}


def test_the_wait_counts_the_held_back_calls(frozen: FrozenDateTimeFactory) -> None:
    frozen.tick(18)
    spend_minute(300)

    assert quota.wait_s(100, HEATMAP_THRESHOLD, held_back=200) == 42  # 600 > 540 this minute


def test_reserve_up_to_takes_what_fits_and_counts_only_that(
    frozen: FrozenDateTimeFactory,
) -> None:
    spend_minute(350)

    assert quota.reserve_up_to(100, HEATMAP_THRESHOLD) == 70  # 420 - 350
    assert quota.reserve_up_to(10, HEATMAP_THRESHOLD) == 0
    assert quota.room(1.0)["m"] == 600 - 420
    assert quota.reserve_up_to(100, 1.0, held_back=100) == 20  # 420 + 20 + 100 = 540


def test_reserve_up_to_with_a_paid_key_takes_everything(frozen: FrozenDateTimeFactory) -> None:
    with override_settings(OPEN_METEO_API_KEY="x"):
        assert quota.reserve_up_to(10_000, HEATMAP_THRESHOLD) == 10_000
