"""The opening explorer (ADR-037): the moves after a line in the player's games."""

from datetime import UTC, date, datetime, timedelta

import chess
import pytest
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.analytics.queries import EXPLORER_DEPTH, Filters, PlayerAnalytics
from chess_analytics.domain.game import Color, GameResult, Outcome, ParsedPlayer
from chess_analytics.storage.repositories.queries import GameQueries

from .factories import parsed_moves, store_game

pytestmark = pytest.mark.integration

ME_WHITE = ParsedPlayer(Color.WHITE, "uuid-me", "Me", 1500, "win", Outcome.WIN, None)
THEM = ParsedPlayer(Color.BLACK, "uuid-them", "Them", 1500, "resigned", Outcome.LOSS, None)


def line(*uci: str):
    board, moves = chess.Board(), []
    for u in uci:
        move = chess.Move.from_uci(u)
        moves.append((board.san(move), u))
        board.push(move)
    return parsed_moves(*moves)


def play(session_factory, *uci: str, outcome=Outcome.WIN, me_white=True, day=0) -> int:
    me = ParsedPlayer(Color.WHITE, "uuid-me", "Me", 1500, outcome.value, outcome, None)
    them = THEM
    if not me_white:
        me = ParsedPlayer(Color.BLACK, "uuid-me", "Me", 1500, outcome.value, outcome, None)
        them = ParsedPlayer(Color.WHITE, "uuid-them", "Them", 1500, "x", Outcome.LOSS, None)
    return store_game(session_factory, moves=line(*uci), white=me if me_white else them,
                      black=them if me_white else me, result=GameResult.WHITE_WIN,
                      end_time=datetime(2026, 10, 1, tzinfo=UTC) + timedelta(days=day))  # fmt: skip


@pytest.fixture
def stats(session_factory: sessionmaker[Session]):
    with session_factory() as session:
        yield PlayerAnalytics(session)


def me(session_factory) -> int:
    with session_factory() as session:
        return GameQueries(session).find_player(platform="chesscom", username="Me").id


def test_the_moves_after_a_line_with_my_results(session_factory, stats) -> None:
    play(session_factory, "e2e4", "e7e5", "g1f3")  # win
    play(session_factory, "e2e4", "e7e5", "f1c4", outcome=Outcome.LOSS, day=1)
    play(session_factory, "e2e4", "c7c5", outcome=Outcome.DRAW, day=2)
    play(session_factory, "d2d4", "d7d5", day=3)
    play(session_factory, "e2e4", "e7e5", me_white=False, day=4)  # as Black: other tree
    player = me(session_factory)

    start = stats.explorer(player, color="white", moves=[])
    assert (start["games"], start["your_turn"], start["moves"]) == (4, True, [])
    assert [(m["san"], m["games"]) for m in start["next"]] == [("e4", 3), ("d4", 1)]
    e4 = start["next"][0]
    assert (e4["wins"], e4["draws"], e4["losses"], str(e4["score_percent"])) == (1, 1, 1, "50.0")
    assert str(e4["share_percent"]) == "75.0"

    after = stats.explorer(player, color="white", moves=["e2e4", "e7e5"])
    assert after["your_turn"] is True and after["games"] == 2
    assert [m["san"] for m in after["moves"]] == ["e4", "e5"]
    assert [(m["san"], str(m["score_percent"])) for m in after["next"]] == [
        ("Bc4", "0.0"),
        ("Nf3", "100.0"),
    ]  # fmt: skip — same count: alphabetical
    assert after["fen"].startswith("rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w")

    black = stats.explorer(player, color="black", moves=["e2e4"])
    assert (black["games"], black["your_turn"], black["next"][0]["san"]) == (1, True, "e5")


def test_games_ending_on_the_line_count_but_have_no_next_move(session_factory, stats) -> None:
    play(session_factory, "e2e4", "e7e5")  # ends after 1...e5
    play(session_factory, "e2e4", "e7e5", "g1f3", day=1)
    result = stats.explorer(me(session_factory), color="white", moves=["e2e4", "e7e5"])
    assert result["games"] == 2 and [m["games"] for m in result["next"]] == [1]


def test_filters_and_invalid_lines(session_factory, stats) -> None:
    play(session_factory, "e2e4", "e7e5", day=0)
    play(session_factory, "d2d4", "d7d5", day=5)
    player = me(session_factory)
    late = stats.explorer(player, Filters(since=date(2026, 10, 3)), color="white", moves=[])
    assert [m["san"] for m in late["next"]] == ["d4"]
    for color, moves in (("white", ["e2e5"]), ("white", ["e7e5"]), ("green", []),
                         ("white", ["xx"]), ("white", ["e2e4"] * EXPLORER_DEPTH)):  # fmt: skip
        with pytest.raises(ValueError):
            stats.explorer(player, color=color, moves=moves)
