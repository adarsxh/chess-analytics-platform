"""A Lichess sync end to end: the real LichessClient over a mocked transport, the real
sync and processing services, the real schema. No network."""

import json
from datetime import UTC, datetime

import httpx2
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.config import Settings
from chess_analytics.ingestion.lichess.client import LichessClient
from chess_analytics.services.sync import sync_player
from chess_analytics.storage.models.core import Game, GamePlayer, Player
from tests.samples import lichess_game

pytestmark = pytest.mark.integration

CREATED_OCT_2026 = int(datetime(2026, 10, 3, tzinfo=UTC).timestamp() * 1000)
OCT_GAME_TIME = int(datetime(2026, 10, 9, tzinfo=UTC).timestamp() * 1000)
USER = {"id": "player_b", "username": "Player_B", "createdAt": CREATED_OCT_2026}


class FakeLichess:
    """Answers like Lichess: the user, and one game in October."""

    def __init__(self) -> None:
        self.exports: list[str] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/api/user/player_b":
            return httpx2.Response(200, json=USER)
        if request.url.path == "/api/games/user/player_b":
            self.exports.append(request.url.params["since"])
            since = int(request.url.params["since"])
            until = int(request.url.params["until"])
            games = [lichess_game(createdAt=OCT_GAME_TIME, lastMoveAt=OCT_GAME_TIME + 60_000)]
            body = "".join(json.dumps(g) + "\n" for g in games if since <= g["createdAt"] <= until)
            return httpx2.Response(200, text=body)
        return httpx2.Response(404)


def client(fake: FakeLichess) -> LichessClient:
    settings = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://u:p@localhost/db",
        lichess_base_url="https://lichess.test",
    )
    return LichessClient.from_settings(
        settings,
        transport=httpx2.MockTransport(fake),
        now=lambda: datetime(2026, 11, 20, tzinfo=UTC),
    )


def test_lichess_games_reach_core(session_factory: sessionmaker[Session]) -> None:
    fake = FakeLichess()
    summary = sync_player("player_b", source=client(fake), session_factory=session_factory)

    assert summary.status == "succeeded"
    assert (summary.archives_checked, summary.games_seen, summary.games_processed) == (2, 1, 1)
    with session_factory() as session:
        game = session.scalar(select(Game))
        assert (game.platform, game.platform_game_id, game.time_class) == (
            "lichess", "abcd1234", "rapid",
        )  # fmt: skip
        sides = session.execute(
            select(Player.username, GamePlayer.result_code)
            .join(GamePlayer, GamePlayer.player_id == Player.id)
            .order_by(GamePlayer.color.desc())  # white first
        ).all()
        assert [tuple(s) for s in sides] == [("Player_A", "checkmated"), ("Player_B", "win")]


def test_resync_skips_finished_months(session_factory: sessionmaker[Session]) -> None:
    fake = FakeLichess()
    sync_player("player_b", source=client(fake), session_factory=session_factory)
    fake.exports.clear()

    again = sync_player("player_b", source=client(fake), session_factory=session_factory)

    assert again.status == "succeeded"
    assert (again.archives_checked, again.archives_not_modified) == (2, 1)
    november = str(int(datetime(2026, 11, 1, tzinfo=UTC).timestamp() * 1000))
    assert fake.exports == [november]  # October was complete: not downloaded again


def test_same_username_on_both_platforms_is_two_players(
    session_factory: sessionmaker[Session],
) -> None:
    sync_player("player_b", source=client(FakeLichess()), session_factory=session_factory)
    with session_factory.begin() as session:
        session.add(Player(platform="chesscom", platform_uuid="uuid-b", username="Player_B"))

    with session_factory() as session:
        platforms = session.scalars(
            select(Player.platform).where(Player.username == "Player_B").order_by(Player.platform)
        ).all()
    assert platforms == ["chesscom", "lichess"]
