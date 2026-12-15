"""The e2e stub's synthetic games must pass the strict mapper; otherwise the e2e test
would fail for a confusing reason. Cheap to check here, without Docker."""

import json
from pathlib import Path

from chess_analytics.ingestion.chesscom.mapping import to_parsed_game

FIXTURE = Path(__file__).parents[1] / "e2e" / "chesscom_fixture.json"


def test_e2e_fixture_games_are_valid_chesscom_games() -> None:
    games = json.loads(FIXTURE.read_text())["games"]["2026/10"]
    parsed = [to_parsed_game(game) for game in games]
    assert [g.result for g in parsed] == ["black_win", "white_win"]


def test_e2e_fixture_games_are_valid_lichess_games() -> None:
    from chess_analytics.ingestion.lichess.mapping import profile_country
    from chess_analytics.ingestion.lichess.mapping import to_parsed_game as lichess_game

    fixture = json.loads((FIXTURE.parent / "lichess_fixture.json").read_text())
    parsed = [lichess_game(game) for game in fixture["games"]]
    assert [(g.black.username, g.black.outcome) for g in parsed] == [("E2E_Lichess", "win")]
    assert profile_country(fixture["opponent_profiles"]["lichess_opponent"]) == "DE"
