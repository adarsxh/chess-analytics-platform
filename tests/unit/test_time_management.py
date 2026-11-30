"""The time-management definitions (ADR-031): clock before a move, time trouble, think time."""

import pytest

from chess_analytics.analytics import time_management as tm


def test_clock_before_adds_the_time_spent_and_takes_the_increment_back() -> None:
    assert tm.clock_before(50_000, 10_000, 0) == 60_000
    assert tm.clock_before(50_000, 10_000, None) == 60_000
    # 3|2: I had 18.5 s, thought 3 s, earned 2 s: 17.5 s after the move.
    assert tm.clock_before(17_500, 3_000, 2) == 18_500


@pytest.mark.parametrize(
    ("clock_ms", "base_seconds", "trouble"),
    [(59_999, 600, True), (60_000, 600, False), (17_999, 180, True), (18_000, 180, False),
     (5_999, 60, True), (0, 600, True)],
)  # fmt: skip
def test_time_trouble_is_strictly_under_ten_percent_of_the_start(
    clock_ms: int, base_seconds: int, trouble: bool
) -> None:
    assert tm.in_time_trouble(clock_ms, base_seconds) is trouble
    assert tm.clock_bucket(clock_ms, base_seconds) == ("time_trouble" if trouble else "enough_time")


@pytest.mark.parametrize(
    ("spent_ms", "bucket"),
    [(-200, "under_2s"), (0, "under_2s"), (1_999, "under_2s"), (2_000, "2_to_5s"),
     (4_999, "2_to_5s"), (5_000, "5_to_15s"), (15_000, "15_to_30s"), (29_999, "15_to_30s"),
     (30_000, "30s_plus"), (400_000, "30s_plus")],
)  # fmt: skip
def test_think_time_buckets_have_exclusive_upper_bounds(spent_ms: int, bucket: str) -> None:
    assert tm.think_time(spent_ms) == bucket


def test_a_game_reaches_time_trouble_by_the_clock_or_by_running_out() -> None:
    assert tm.reached_time_trouble([500_000, 59_000, 61_000], 600, "win")
    assert not tm.reached_time_trouble([500_000, 60_000], 600, "win")
    assert not tm.reached_time_trouble([None], 600, "resigned")
    assert tm.reached_time_trouble([300_000], 600, "timeout")  # flagged before moving again
    assert tm.reached_time_trouble([], 600, "timevsinsufficient")  # flagged, drawn
