"""Lichess game JSON → ParsedGame, on synthetic games shaped like a real export."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from chess_analytics.domain.game import (
    Color,
    GameResult,
    InvalidGameError,
    Outcome,
    TimeClass,
    UnsupportedGameError,
)
from chess_analytics.ingestion.lichess.mapping import profile_country, to_parsed_game
from tests.samples import lichess_game


def test_maps_a_finished_game() -> None:
    game = to_parsed_game(lichess_game())

    assert game.platform == "lichess"
    assert game.platform_game_id == "abcd1234"
    assert game.url == "https://lichess.org/abcd1234"
    assert game.time_class is TimeClass.RAPID
    assert (game.time_control, game.base_seconds, game.increment_seconds) == ("600+5", 600, 5)
    assert game.start_time == datetime(2026, 9, 21, 18, 30, 5, tzinfo=UTC)
    assert game.end_time == datetime(2026, 9, 21, 18, 31, 5, tzinfo=UTC)
    assert game.result is GameResult.BLACK_WIN
    assert (game.source_eco, game.source_opening_name) == ("C00", "Barnes Opening: Fool's Mate")
    assert [m.san for m in game.moves] == ["f3", "e5", "g4", "Qh4#"]
    # Clocks come from the PGN; time spent counts the 5 s increment.
    assert [m.time_spent_ms for m in game.moves] == [5000, 5000, 7000, 4000]


def test_players_get_rating_after_the_game_and_shared_result_codes() -> None:
    game = to_parsed_game(lichess_game())

    assert game.white.platform_uuid == "player_a"
    assert game.white.username == "Player_A"
    assert game.white.rating_after == 1494  # 1500 before, -6
    assert (game.white.result_code, game.white.outcome) == ("checkmated", Outcome.LOSS)
    assert (game.black.result_code, game.black.outcome) == ("win", Outcome.WIN)
    assert game.black.source_accuracy == Decimal(99)


def test_unanalysed_game_has_no_accuracy() -> None:
    players = lichess_game()["players"]
    for side in players.values():
        del side["analysis"]
    game = to_parsed_game(lichess_game(players=players))
    assert game.white.source_accuracy is None


@pytest.mark.parametrize(
    ("speed", "time_class"),
    [("ultraBullet", TimeClass.BULLET), ("bullet", TimeClass.BULLET),
     ("blitz", TimeClass.BLITZ), ("classical", TimeClass.CLASSICAL)],
)  # fmt: skip
def test_speeds_become_time_classes(speed: str, time_class: TimeClass) -> None:
    assert to_parsed_game(lichess_game(speed=speed)).time_class is time_class


def test_correspondence_is_stored_like_daily() -> None:
    game = to_parsed_game(lichess_game(speed="correspondence", clock=None, daysPerTurn=3))
    assert game.time_class is TimeClass.DAILY
    assert (game.time_control, game.base_seconds, game.increment_seconds) == (
        "1/259200",
        259200,
        None,
    )
    assert game.moves[2].time_spent_ms is None  # per-move allowances: no countdown


@pytest.mark.parametrize(
    ("status", "winner", "white_code", "black_code"),
    [
        ("resign", "black", "resigned", "win"),
        ("outoftime", "white", "win", "timeout"),
        ("timeout", "white", "win", "abandoned"),
        ("draw", None, "draw", "draw"),
        ("stalemate", None, "stalemate", "stalemate"),
        ("outoftime", None, "timevsinsufficient", "timevsinsufficient"),
    ],
)
def test_statuses_become_shared_result_codes(
    status: str, winner: str | None, white_code: str, black_code: str
) -> None:
    result = {"white": "1-0", "black": "0-1", None: "1/2-1/2"}[winner]
    pgn = lichess_game()["pgn"].replace("0-1", result)
    game = to_parsed_game(lichess_game(status=status, winner=winner, pgn=pgn))
    assert (game.white.result_code, game.black.result_code) == (white_code, black_code)


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"variant": "chess960"}, "unsupported variant"),
        ({"status": "aborted"}, "unfinished"),
        ({"players": {"white": {"aiLevel": 3}, "black": lichess_game()["players"]["black"]}},
         "computer"),
        ({"players": {"white": {}, "black": lichess_game()["players"]["black"]}}, "anonymous"),
    ],
)  # fmt: skip
def test_games_we_do_not_process_are_unsupported(overrides: dict, reason: str) -> None:
    with pytest.raises(UnsupportedGameError, match=reason):
        to_parsed_game(lichess_game(**overrides))


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"winner": "white"}, "result mismatch"),
        ({"moves": "f3 e5 g4 Qh5"}, "moves differ"),
        ({"speed": "hyperBullet"}, "unknown speed"),
        ({"status": "mystery"}, "unknown status"),
        ({"clock": None}, "malformed"),
    ],
)
def test_inconsistent_games_are_rejected(overrides: dict, reason: str) -> None:
    with pytest.raises(InvalidGameError, match=reason):
        to_parsed_game(lichess_game(**overrides))


@pytest.mark.parametrize(
    ("profile", "country"),
    [
        ({"flag": "IN"}, "IN"),
        ({"country": "DE"}, "DE"),  # older profiles
        ({"flag": "GB-ENG"}, "XE"),  # same code as Chess.com's England
        ({"flag": "GB-NIR"}, "GB"),
        ({"flag": "_earth"}, None),
        ({}, None),
    ],
)
def test_profile_country(profile: dict, country: str | None) -> None:
    assert profile_country({"id": "x", "profile": profile}) == country


def test_closed_account_has_no_country() -> None:
    assert profile_country({"id": "x", "disabled": True}) is None


def test_colors_are_mapped_per_side() -> None:
    game = to_parsed_game(lichess_game())
    assert (game.white.color, game.black.color) == (Color.WHITE, Color.BLACK)
