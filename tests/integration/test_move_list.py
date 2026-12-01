"""The move list (Phase 15): the moves behind one chart segment. It uses the same
move_facts as the statistics, whose buckets are checked against the Python reference
definitions in test_weaknesses.py and test_time_management.py; here: that every segment
lists exactly the moves the charts count, newest first, with what the board needs."""

from datetime import date

import pytest
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.analytics.queries import (
    MOVE_DIMENSIONS,
    MOVE_KINDS,
    MOVE_LABELS,
    Filters,
    PlayerAnalytics,
)
from chess_analytics.domain.game import TimeClass

from .test_time_management import (
    BLITZ,
    BLITZ_LABELS,
    RAPID,
    RAPID_LABELS,
    analyse,
    player_id,
    store,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def stats(session_factory: sessionmaker[Session]):
    with session_factory() as session:
        yield PlayerAnalytics(session)


@pytest.fixture
def games(session_factory) -> dict[str, int]:
    rapid = store(session_factory, clocks=RAPID)  # day 0, as White
    blitz = store(session_factory, clocks=BLITZ, me_white=False, time_class=TimeClass.BLITZ,
                  base=180, increment=2, day=1)  # fmt: skip
    daily = store(session_factory, clocks=[(1_000, 500), (1_000, 500), (1_000, 500)],
                  time_class=TimeClass.DAILY, base=86_400, day=2)  # fmt: skip
    analyse(session_factory, rapid, RAPID_LABELS)
    analyse(session_factory, blitz, BLITZ_LABELS)
    analyse(session_factory, daily, [("blunder", "50"), ("best", "0"), ("good", "3")])
    return {"rapid": rapid, "blitz": blitz, "daily": daily}


def chart_counts(stats, me) -> dict[tuple[str, str, str], int]:
    """(dimension, bucket, label) → number of moves, from the statistics endpoints."""
    weak, time = stats.weaknesses(me), stats.time_management(me)
    groups = {"phase": weak["by_phase"], "position": weak["by_position"],
              "clock": time["by_clock"], "think_time": time["by_think_time"]}  # fmt: skip
    counts = {}
    for dimension, rows in groups.items():
        for row in rows:
            for kind, label in MOVE_KINDS:
                per_100 = row[f"{kind}_per_100"]
                counts[(dimension, row[dimension], label)] = (
                    0 if per_100 is None else round(per_100 * row["moves"] / 100)
                )
    return counts


def test_every_segment_lists_exactly_the_moves_the_charts_count(session_factory, games,
                                                                 stats) -> None:  # fmt: skip
    me = player_id(session_factory)
    expected = chart_counts(stats, me)
    assert len(expected) == sum(len(b) for b in MOVE_DIMENSIONS.values()) * len(MOVE_LABELS)
    for (dimension, bucket, label), count in expected.items():
        listed = stats.moves(me, dimension=dimension, bucket=bucket, label=label)
        assert listed["total"] == len(listed["moves"]) == count, (dimension, bucket, label)
    # The daily game's moves have a phase and a position, but no clock: in phase lists only.
    blunders = stats.moves(me, dimension="phase", bucket="opening", label="blunder")["moves"]
    assert {m["game_id"] for m in blunders} == {games["rapid"], games["daily"]}


def test_listed_moves_carry_what_the_board_needs(session_factory, games, stats) -> None:
    me = player_id(session_factory)

    blunders = stats.moves(me, dimension="clock", bucket="time_trouble", label="blunder")
    great = stats.moves(me, dimension="clock", bucket="time_trouble", label="great")

    # In time trouble: rapid ply 9 (59.9 s before it, a blunder), blitz ply 4 (17.8 s, Great).
    (rapid,) = blunders["moves"]
    (blitz,) = great["moves"]
    assert (rapid["game_id"], rapid["ply"], blitz["game_id"], blitz["ply"]) == (
        games["rapid"], 9, games["blitz"], 4,
    )  # fmt: skip
    assert (blitz["color"], blitz["move_number"], blitz["time_class"]) == ("black", 2, "blitz")
    assert (rapid["color"], rapid["move_number"], rapid["san"]) == ("white", 5, "m9")
    assert (rapid["time_spent_ms"], rapid["clock_before_ms"]) == (29_900, 59_900)
    assert str(rapid["win_loss"]) == "33" and rapid["best_move_uci"] == "a2a3"
    assert (rapid["opponent"], rapid["opponent_rating"]) == ("Them", 1500)


def test_limit_filters_and_invalid_segments(session_factory, games, stats) -> None:
    me = player_id(session_factory)
    first = stats.moves(me, dimension="phase", bucket="opening", label="blunder", limit=1)
    assert (first["total"], len(first["moves"])) == (2, 1)
    assert first["moves"][0]["game_id"] == games["daily"]  # the newest
    late = stats.moves(me, Filters(since=date(2026, 10, 2)), dimension="phase",
                       bucket="opening", label="blunder")  # fmt: skip
    assert [m["game_id"] for m in late["moves"]] == [games["daily"]]
    for dimension, bucket, label in [("phase", "time_trouble", "blunder"),
                                     ("colour", "white", "blunder"),
                                     ("phase", "opening", "forced")]:  # fmt: skip
        with pytest.raises(ValueError):
            stats.moves(me, dimension=dimension, bucket=bucket, label=label)
