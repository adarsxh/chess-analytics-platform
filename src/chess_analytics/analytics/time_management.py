"""How a player's clock relates to their errors (ADR-031).

Definitions (agreed 2026-12-01):

- **Clock before a move**: the mover's clock when they started thinking, i.e. their clock
  after the move plus the time spent on it, minus the increment it earned.
- **Time trouble**: a move made with under 10 % of the starting clock left (60 s in 10|0,
  18 s in 3|0, 6 s in 1|0). The increment is ignored: the main user plays without one.
- **Think time**: the time spent on the move, in 5 buckets (< 2 s, 2–5, 5–15, 15–30, 30 s+).
- A **game reached time trouble** if the player's clock after any of their moves was under
  the threshold (so their next move, if any, was in time trouble), or they ran out of time.

Only timed games: daily games give each move a fresh allowance, so they have no single
clock to run short of. Moves are the player's analysed, non-forced moves, as for accuracy;
games are all timed games matching the filters. Computed in SQL at read time
(analytics/queries.py); the functions below define the same rules for the tests.
"""

from collections.abc import Iterable

TIME_TROUBLE_PERCENT = 10  # of the starting clock; an integer so SQL and Python agree exactly

CLOCK_BUCKETS = ("enough_time", "time_trouble")
# (name, upper bound in seconds, exclusive); the last is unbounded.
THINK_TIME_BUCKETS = (
    ("under_2s", 2),
    ("2_to_5s", 5),
    ("5_to_15s", 15),
    ("15_to_30s", 30),
    ("30s_plus", None),
)
# Chess.com result codes for running out of time: lost, or drawn because the opponent
# couldn't have mated.
OUT_OF_TIME = ("timeout", "timevsinsufficient")


def clock_before(clock_after_ms: int, spent_ms: int, increment_seconds: int | None) -> int:
    return clock_after_ms + spent_ms - (increment_seconds or 0) * 1000


def in_time_trouble(clock_ms: int, base_seconds: int) -> bool:
    """Under TIME_TROUBLE_PERCENT % of the starting clock (strictly)."""
    return clock_ms * 100 < TIME_TROUBLE_PERCENT * base_seconds * 1000


def clock_bucket(clock_before_ms: int, base_seconds: int) -> str:
    return "time_trouble" if in_time_trouble(clock_before_ms, base_seconds) else "enough_time"


def think_time(spent_ms: int) -> str:
    for name, upper in THINK_TIME_BUCKETS:
        if upper is None or spent_ms < upper * 1000:
            return name
    raise AssertionError("unreachable: the last bucket is unbounded")


def reached_time_trouble(
    clocks_after_ms: Iterable[int | None], base_seconds: int, result_code: str
) -> bool:
    """`clocks_after_ms`: the player's clock after each of their moves."""
    return result_code in OUT_OF_TIME or any(
        clock is not None and in_time_trouble(clock, base_seconds) for clock in clocks_after_ms
    )
