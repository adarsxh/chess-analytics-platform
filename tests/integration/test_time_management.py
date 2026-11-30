"""Time management in SQL (ADR-031) against the Python reference definitions."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.analytics import time_management as tm
from chess_analytics.analytics.accuracy import game_accuracy
from chess_analytics.analytics.queries import Filters, PlayerAnalytics
from chess_analytics.domain.game import (
    Color,
    GameResult,
    Outcome,
    ParsedMove,
    ParsedPlayer,
    TimeClass,
)
from chess_analytics.engine.base import Score
from chess_analytics.storage.repositories.queries import GameQueries

from .factories import store_analysis, store_game

pytestmark = pytest.mark.integration

BOARD = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
ME = ParsedPlayer(Color.WHITE, "uuid-me", "Me", 1500, "win", Outcome.WIN, None)
THEM = ParsedPlayer(Color.BLACK, "uuid-them", "Them", 1500, "resigned", Outcome.LOSS, None)


def store(session_factory, *, clocks: list[tuple[int | None, int | None]], me_white=True,
          time_class=TimeClass.RAPID, base=600, increment=0, result_code="win",
          outcome=Outcome.WIN, day=0) -> int:  # fmt: skip
    """A game whose ply i has (clock after, time spent) = clocks[i - 1]."""
    moves = tuple(
        ParsedMove(
            ply=i, san=f"m{i}", uci="a2a3", fen_after=BOARD, clock_ms=clock, time_spent_ms=spent
        )  # fmt: skip
        for i, (clock, spent) in enumerate(clocks, start=1)
    )
    me = replace(ME, result_code=result_code, outcome=outcome)
    them = THEM
    if not me_white:
        me, them = replace(me, color=Color.BLACK), replace(them, color=Color.WHITE)
    return store_game(
        session_factory,
        moves=moves,
        white=me if me_white else them,
        black=them if me_white else me,
        result=GameResult.WHITE_WIN,
        time_class=time_class,
        base_seconds=base,
        increment_seconds=increment,
        end_time=datetime(2026, 10, 1, 12, tzinfo=UTC) + timedelta(days=day),
    )


def analyse(session_factory, game_id: int, labels: list[tuple[str, str]]) -> None:
    store_analysis(session_factory, game_id, [Score(cp=0)] * (len(labels) + 1), labels)


def expected(games) -> tuple[dict, dict]:
    """The Python reference: bucket each of my analysed timed moves."""
    by_clock, by_think = {}, {}
    for clocks, me_white, base, increment, labels in games:
        for ply, ((clock, spent), (label, loss)) in enumerate(zip(clocks, labels, strict=True), 1):
            if (ply % 2 == 1) != me_white or label == "forced":
                continue
            move = (label, float(loss))
            before = tm.clock_before(clock, spent, increment)
            by_clock.setdefault(tm.clock_bucket(before, base), []).append(move)
            by_think.setdefault(tm.think_time(spent), []).append(move)
    return by_clock, by_think


def check(rows: list[dict], key: str, expected: dict) -> None:
    for row in rows:
        moves = expected.get(row[key], [])
        assert row["moves"] == len(moves), row
        if not moves:
            assert row["accuracy"] is None and row["blunders_per_100"] is None
            continue
        assert row["accuracy"] == round(Decimal(game_accuracy(loss for _, loss in moves)), 1)
        for kind, label in (("blunders", "blunder"), ("mistakes", "mistake"),
                            ("inaccuracies", "inaccuracy")):  # fmt: skip
            count = sum(1 for lab, _ in moves if lab == label)
            assert row[f"{kind}_per_100"] == round(Decimal(count) * 100 / len(moves), 1), row


def player_id(session_factory) -> int:
    with session_factory() as session:
        return GameQueries(session).find_player(platform="chesscom", username="Me").id


@pytest.fixture
def stats(session_factory: sessionmaker[Session]):
    with session_factory() as session:
        yield PlayerAnalytics(session)


# 10|0 as White. My moves (odd plies), clock before / spent: 600 s / 1 s (forced, left out),
# 599 / 100, 499 / 439, exactly 60 / 0.1 (not trouble: strictly under), 59.9 / 29.9
# (trouble). Black's clocks are low throughout and must be ignored.
RAPID = [(599_000, 1_000), (5_000, 1_000), (499_000, 100_000), (4_000, 1_000),
         (60_000, 439_000), (3_000, 1_000), (59_900, 100), (2_000, 1_000),
         (30_000, 29_900), (1_000, 1_000)]  # fmt: skip
RAPID_LABELS = [("forced", "0"), ("best", "0"), ("blunder", "40"), ("good", "3"),
                ("mistake", "22"), ("best", "0"), ("inaccuracy", "12"), ("good", "2"),
                ("blunder", "33"), ("best", "0")]  # fmt: skip
# 3|2 as Black, trouble under 18 s. Ply 2: 17.5 s left after it, but 20.5 s before it
# (17.5 + 5 − 2): not trouble; exactly 5 s of thought is "5 to 15 s". Ply 4: 17.8 s
# before (17.5 + 2.3 − 2): trouble, though forgetting the increment would make it 19.8 s.
BLITZ = [(178_000, 4_000), (17_500, 5_000), (170_000, 9_000), (17_500, 2_300)]
BLITZ_LABELS = [("best", "0"), ("mistake", "24"), ("best", "0"), ("blunder", "45")]


def test_moves_by_clock_and_think_time_match_the_definitions(session_factory, stats) -> None:
    rapid = store(session_factory, clocks=RAPID)
    blitz = store(session_factory, clocks=BLITZ, me_white=False, time_class=TimeClass.BLITZ,
                  base=180, increment=2, day=1)  # fmt: skip
    # A daily game is left out entirely, even analysed and short on "clock".
    daily = store(session_factory, clocks=[(1_000, 500), (1_000, 500)],
                  time_class=TimeClass.DAILY, base=86_400, day=2)  # fmt: skip
    analyse(session_factory, rapid, RAPID_LABELS)
    analyse(session_factory, blitz, BLITZ_LABELS)
    analyse(session_factory, daily, [("blunder", "50"), ("best", "0")])

    result = stats.time_management(player_id(session_factory))

    by_clock, by_think = expected([
        (RAPID, True, 600, 0, RAPID_LABELS),
        (BLITZ, False, 180, 2, BLITZ_LABELS),
    ])  # fmt: skip
    assert [r["clock"] for r in result["by_clock"]] == ["enough_time", "time_trouble"]
    assert [r["think_time"] for r in result["by_think_time"]] == [
        "under_2s", "2_to_5s", "5_to_15s", "15_to_30s", "30s_plus",
    ]  # fmt: skip
    # Rapid: 3 enough + 1 trouble (one forced move left out); blitz: 1 + 1.
    assert [r["moves"] for r in result["by_clock"]] == [3 + 1, 1 + 1]
    check(result["by_clock"], "clock", by_clock)
    check(result["by_think_time"], "think_time", by_think)
    coverage = result["coverage"]
    assert (coverage["analysed_games"], coverage["total_games"]) == (2, 2)


def test_games_reaching_time_trouble(session_factory, stats) -> None:
    store(session_factory, clocks=RAPID)  # my clock 59.9 s after ply 7: reached, a win
    # Lost on time while my clock still showed 70 s after my last move: reached.
    store(session_factory, clocks=[(500_000, 100_000), (1_000, 1_000), (70_000, 430_000)],
          result_code="timeout", outcome=Outcome.LOSS, day=1)  # fmt: skip
    # Plenty of time, a draw; Black's clock (even plies) is low and doesn't count.
    store(session_factory, clocks=[(500_000, 100_000), (1_000, 1_000)],
          result_code="agreed", outcome=Outcome.DRAW, day=2)  # fmt: skip
    store(session_factory, clocks=[(1_000, 500)], time_class=TimeClass.DAILY, base=86_400,
          day=3)  # fmt: skip
    me = player_id(session_factory)

    games = {row["clock"]: row for row in stats.time_management(me)["games"]}

    assert (games["time_trouble"]["games"], games["time_trouble"]["wins"],
            games["time_trouble"]["losses"]) == (2, 1, 1)  # fmt: skip
    assert games["time_trouble"]["score_percent"] == Decimal("50.0")
    assert (games["enough_time"]["games"], games["enough_time"]["draws"]) == (1, 1)
    coverage = stats.time_management(me)["coverage"]
    assert (coverage["analysed_games"], coverage["total_games"]) == (0, 3)

    blitz_only = stats.time_management(me, Filters(time_class="blitz"))
    assert [r["games"] for r in blitz_only["games"]] == [0, 0]
    assert blitz_only["coverage"]["percent"] is None
    assert all(r["moves"] == 0 for r in blitz_only["by_clock"] + blitz_only["by_think_time"])
