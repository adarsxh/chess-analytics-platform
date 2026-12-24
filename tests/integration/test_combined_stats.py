"""Statistics over all the accounts the signed-in user owns, together (ADR-040, ADR-054)."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.api.app import create_app
from chess_analytics.api.dependencies import get_profile_fetcher, get_session_factory
from chess_analytics.domain.game import Color, GameResult, Outcome, ParsedPlayer, TimeClass

from .factories import store_game
from .ownership import FakeProfiles, own

pytestmark = pytest.mark.integration


def side(color: Color, uuid: str, name: str, rating: int, code: str, outcome: Outcome):
    return ParsedPlayer(color, uuid, name, rating, code, outcome, None)


@pytest.fixture
def profiles() -> FakeProfiles:
    return FakeProfiles()


@pytest.fixture
def api(make_settings, session_factory: sessionmaker[Session], profiles) -> Iterator[TestClient]:
    app = create_app(make_settings())
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    app.dependency_overrides[get_profile_fetcher] = lambda: profiles
    with TestClient(app) as client:
        token = client.post(
            "/api/v1/auth/register",
            json={"email": "me@example.test", "password": "a long password"},
        )
        client.headers["Authorization"] = f"Bearer {token.json()['token']}"
        yield client  # fmt: skip


@pytest.fixture
def two_platforms(session_factory) -> None:
    """A Chess.com win as White (1500) and a Lichess loss as Black (1900)."""
    store_game(
        session_factory,
        white=side(Color.WHITE, "uuid-me", "MeOnChesscom", 1500, "win", Outcome.WIN),
        black=side(Color.BLACK, "uuid-a", "OppA", 1480, "resigned", Outcome.LOSS),
    )
    store_game(session_factory, platform="lichess", time_class=TimeClass.BLITZ,
               result=GameResult.WHITE_WIN,
               white=side(Color.WHITE, "oppb", "OppB", 1910, "win", Outcome.WIN),
               black=side(Color.BLACK, "meonlichess", "MeOnLichess", 1900, "checkmated",
                          Outcome.LOSS))  # fmt: skip


def save(api: TestClient, platform: str, username: str) -> None:
    response = api.post("/api/v1/me/players", json={"platform": platform, "username": username})
    assert response.status_code == 201, response.text


def test_combined_stats_cover_every_linked_account(api, profiles, two_platforms) -> None:
    own(api, profiles, "chesscom", "MeOnChesscom")
    own(api, profiles, "lichess", "MeOnLichess")

    overview = api.get("/api/v1/me/stats/overview").json()
    assert overview["total"]["games"] == 2
    assert (overview["total"]["wins"], overview["total"]["losses"]) == (1, 1)
    assert set(overview["by_time_class"]) == {"rapid", "blitz"}
    assert set(overview["by_color"]) == {"white", "black"}


def test_ratings_stay_per_platform(api, profiles, two_platforms) -> None:
    own(api, profiles, "chesscom", "MeOnChesscom")
    own(api, profiles, "lichess", "MeOnLichess")

    history = api.get("/api/v1/me/stats/rating-history").json()
    assert [(p["platform"], p["time_class"], p["rating"]) for p in history] == [
        ("chesscom", "rapid", 1500), ("lichess", "blitz", 1900),
    ]  # fmt: skip


def test_filters_apply_to_the_combined_games(api, profiles, two_platforms) -> None:
    own(api, profiles, "chesscom", "MeOnChesscom")
    own(api, profiles, "lichess", "MeOnLichess")
    blitz = api.get("/api/v1/me/stats/overview", params={"time_class": "blitz"}).json()
    assert blitz["total"]["games"] == 1 and blitz["total"]["losses"] == 1


def test_only_owned_accounts_count(api, profiles, two_platforms) -> None:
    """ADR-054: a saved profile (a friend's) never mixes into "my" stats."""
    own(api, profiles, "lichess", "MeOnLichess")
    save(api, "chesscom", "MeOnChesscom")  # saved, not verified
    assert api.get("/api/v1/me/stats/overview").json()["total"]["games"] == 1


def test_without_owned_accounts_it_says_so(api) -> None:
    response = api.get("/api/v1/me/stats/overview")
    assert (response.status_code, response.json()) == (
        404,
        {"detail": "verify a chess account first"},
    )


def test_combined_stats_need_a_session(make_settings, session_factory) -> None:
    app = create_app(make_settings())
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    with TestClient(app) as anonymous:
        assert anonymous.get("/api/v1/me/stats/overview").status_code == 401


def test_combined_game_list(api, profiles, two_platforms) -> None:
    own(api, profiles, "chesscom", "MeOnChesscom")
    own(api, profiles, "lichess", "MeOnLichess")
    listing = api.get("/api/v1/me/stats/games").json()
    assert listing["total"] == 2
    assert {(g["platform"], g["outcome"]) for g in listing["games"]} == {
        ("chesscom", "win"), ("lichess", "loss"),
    }  # fmt: skip
    losses = api.get("/api/v1/me/stats/games", params={"outcome": "loss", "limit": 1}).json()
    assert (losses["total"], losses["games"][0]["opponent_username"]) == (1, "OppB")
