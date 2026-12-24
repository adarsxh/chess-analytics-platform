"""API v1 endpoints over HTTP (FastAPI TestClient) against the real migrated schema.

The app's session factory is replaced by the test one, so everything an endpoint does
happens inside the test's transaction and is rolled back afterwards.
"""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.analytics.accuracy import game_accuracy
from chess_analytics.api.app import create_app
from chess_analytics.api.dependencies import get_profile_fetcher, get_session_factory
from chess_analytics.classification.moves import CLASSIFIER_VERSION
from chess_analytics.domain.game import (
    Color,
    GameResult,
    Outcome,
    ParsedMove,
    ParsedPlayer,
    TimeClass,
)
from chess_analytics.engine.base import EngineError
from chess_analytics.services.analyse import _analyse_key, analyse_game, queue_all_for_analysis
from chess_analytics.storage.models.core import Game
from chess_analytics.storage.repositories.core import CoreRepository
from chess_analytics.storage.repositories.jobs import JobRepository
from chess_analytics.storage.repositories.players import PlayerRepository
from chess_analytics.storage.repositories.queries import GameQueries
from tests.fakes import FakeEngine

from .factories import make_parsed_game, make_raw_game, store_game
from .ownership import FakeProfiles, own

pytestmark = pytest.mark.integration

ME = ParsedPlayer(Color.WHITE, "uuid-me", "Adarsxh1", 1500, "win", Outcome.WIN, Decimal("88.5"))


@pytest.fixture
def profiles() -> FakeProfiles:
    return FakeProfiles()


@pytest.fixture
def anonymous(
    make_settings, session_factory: sessionmaker[Session], profiles: FakeProfiles
) -> Iterator[TestClient]:
    """A client that has not signed in."""
    app = create_app(make_settings())
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    app.dependency_overrides[get_profile_fetcher] = lambda: profiles
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def client(anonymous: TestClient) -> TestClient:
    """A client signed in as a fresh user (every endpoint but register/login needs one)."""
    response = anonymous.post(
        "/api/v1/auth/register",
        json={"email": "tester@example.test", "password": "a long password"},
    )
    assert response.status_code == 201, response.text
    anonymous.headers["Authorization"] = f"Bearer {response.json()['token']}"
    return anonymous


def add_game(session_factory, *, minutes_ago: int, me_white: bool = True, **overrides) -> int:
    """Store one processed game for the player "Adarsxh1" against a fresh opponent."""
    with session_factory.begin() as session:
        n = minutes_ago
        opponent = ParsedPlayer(Color.BLACK, f"uuid-opp-{n}", f"opp{n}", 1400 + n,
                                "resigned", Outcome.LOSS, None)  # fmt: skip
        white, black = (
            (ME, opponent)
            if me_white
            else (
                replace(opponent, color=Color.WHITE, result_code="win", outcome=Outcome.WIN),
                replace(ME, color=Color.BLACK, result_code="resigned", outcome=Outcome.LOSS),
            )
        )
        result = GameResult.WHITE_WIN
        parsed = make_parsed_game(
            white=white, black=black, result=result,
            end_time=datetime(2026, 11, 1, tzinfo=UTC) - timedelta(minutes=minutes_ago),
            **overrides,
        )  # fmt: skip
        raw = make_raw_game(session, platform_game_id=parsed.platform_game_id)
        return CoreRepository(session).save_game(parsed, raw_game_id=raw.id, parser_version=1)


def track(session_factory, username: str = "Adarsxh1") -> None:
    with session_factory.begin() as session:
        player = PlayerRepository(session).resolve_from_game(
            platform="chesscom", platform_uuid="uuid-me", username=username
        )
        PlayerRepository(session).mark_synced(player)


# ------------------------------------------------------------------- sync ---


def test_request_sync_returns_202_with_a_job(client: TestClient) -> None:
    response = client.post("/api/v1/players/Adarsxh1/sync")

    assert response.status_code == 202
    body = response.json()
    assert (body["status"], body["job_type"], body["created"]) == ("queued", "sync_player", True)
    assert body["payload"] == {"platform": "chesscom", "username": "Adarsxh1"}
    assert response.headers["location"] == f"/api/v1/jobs/{body['job_id']}"


def test_repeated_sync_request_returns_the_same_job(client: TestClient) -> None:
    first = client.post("/api/v1/players/adarsxh1/sync").json()
    again = client.post("/api/v1/players/ADARSXH1/sync").json()
    assert again["job_id"] == first["job_id"]
    assert again["created"] is False


@pytest.mark.parametrize(
    "url",
    ["/api/v1/players/bad%20name/sync", "/api/v1/players/x/sync?platform=chess24"],
)
def test_invalid_sync_requests_are_rejected(client: TestClient, url: str) -> None:
    assert client.post(url).status_code == 422


# ------------------------------------------------------------------- jobs ---


def test_job_status(client: TestClient) -> None:
    job_id = client.post("/api/v1/players/adarsxh1/sync").json()["job_id"]

    body = client.get(f"/api/v1/jobs/{job_id}").json()

    assert (body["job_id"], body["status"], body["attempts"], body["max_attempts"]) == (
        job_id, "queued", 0, 3,
    )  # fmt: skip
    assert "locked_by" not in body  # internals stay internal


def test_unknown_job_is_404(client: TestClient) -> None:
    assert client.get("/api/v1/jobs/999999999").status_code == 404


# ---------------------------------------------------------------- players ---


def test_unknown_player_is_404(client: TestClient) -> None:
    response = client.get("/api/v1/players/nobody_here")
    assert response.status_code == 404
    assert "request a sync first" in response.json()["detail"]


def test_player_profile_and_record(client: TestClient, session_factory) -> None:
    add_game(session_factory, minutes_ago=1)
    add_game(session_factory, minutes_ago=2, me_white=False)
    track(session_factory)

    body = client.get("/api/v1/players/ADARSXH1").json()  # case-insensitive

    assert (body["username"], body["platform_uuid"], body["tracked"]) == (
        "Adarsxh1", "uuid-me", True,
    )  # fmt: skip
    assert body["last_synced_at"] is not None
    assert body["record"] == {"games": 2, "wins": 1, "losses": 1, "draws": 0}


# ------------------------------------------------------------------ games ---


def test_games_are_paginated_newest_first(client: TestClient, session_factory) -> None:
    ids = [add_game(session_factory, minutes_ago=n) for n in (3, 1, 2)]  # stored out of order

    page = client.get("/api/v1/players/adarsxh1/games?limit=2").json()
    rest = client.get("/api/v1/players/adarsxh1/games?limit=2&offset=2").json()

    newest_first = [ids[1], ids[2], ids[0]]
    assert [g["game_id"] for g in page["items"]] == newest_first[:2]
    assert [g["game_id"] for g in rest["items"]] == newest_first[2:]
    assert (page["total"], page["limit"], page["offset"]) == (3, 2, 0)


def test_game_summary_is_from_the_players_point_of_view(
    client: TestClient, session_factory
) -> None:
    add_game(session_factory, minutes_ago=5, me_white=False)

    game = client.get("/api/v1/players/adarsxh1/games").json()["items"][0]

    assert (game["color"], game["outcome"], game["result_code"]) == ("black", "loss", "resigned")
    assert (game["opponent_username"], game["opponent_rating_after"]) == ("opp5", 1405)
    assert game["accuracy"] == "88.50"


def test_games_can_be_filtered(client: TestClient, session_factory) -> None:
    add_game(session_factory, minutes_ago=1)  # rapid, win
    add_game(session_factory, minutes_ago=2, me_white=False)  # rapid, loss
    add_game(session_factory, minutes_ago=3, time_class=TimeClass.BLITZ, time_control="180")

    def total(query: str) -> int:
        return client.get(f"/api/v1/players/adarsxh1/games?{query}").json()["total"]

    assert total("time_class=blitz") == 1
    assert total("outcome=loss") == 1
    assert total("time_class=rapid&outcome=win") == 1


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1", "time_class=hyperbullet"])
def test_invalid_list_parameters_are_rejected(
    client: TestClient, session_factory, query: str
) -> None:
    add_game(session_factory, minutes_ago=1)
    assert client.get(f"/api/v1/players/adarsxh1/games?{query}").status_code == 422


def test_game_detail_with_moves(client: TestClient, session_factory) -> None:
    game_id = add_game(session_factory, minutes_ago=1)

    body = client.get(f"/api/v1/games/{game_id}").json()

    assert (body["game_id"], body["result"], body["ply_count"]) == (game_id, "white_win", 2)
    assert body["white"]["username"] == "Adarsxh1"
    assert body["black"]["outcome"] == "loss"
    assert [m["san"] for m in body["moves"]] == ["e4", "e5"]
    assert client.get(f"/api/v1/games/{game_id}?include_moves=false").json()["moves"] == []


def test_unknown_game_is_404(client: TestClient) -> None:
    assert client.get("/api/v1/games/999999999").status_code == 404


# --------------------------------------------------------------- analysis ---


def test_request_analysis_returns_202_with_a_job(client: TestClient, session_factory) -> None:
    game_id = store_game(session_factory)

    response = client.post(f"/api/v1/games/{game_id}/analysis")
    again = client.post(f"/api/v1/games/{game_id}/analysis").json()

    assert response.status_code == 202
    body = response.json()
    assert (body["job_type"], body["payload"], body["created"]) == (
        "analyse_game", {"game_id": game_id}, True,
    )  # fmt: skip
    assert response.headers["location"] == f"/api/v1/jobs/{body['job_id']}"
    assert (again["job_id"], again["created"]) == (body["job_id"], False)


def test_analysis_of_an_unknown_game_is_404(client: TestClient) -> None:
    assert client.post("/api/v1/games/999999999/analysis").status_code == 404
    response = client.get("/api/v1/games/999999999/analysis")
    assert (response.status_code, response.json()["detail"]) == (404, "game 999999999 not found")


def test_analyse_all_queue_progress_and_stop(client: TestClient, session_factory, profiles) -> None:
    games = [add_game(session_factory, minutes_ago=n) for n in (1, 2, 3)]
    analyse_game(games[0], engine=FakeEngine(), session_factory=session_factory)
    own(client, profiles, "chesscom", "Adarsxh1")
    url = "/api/v1/players/adarsxh1/analysis"

    response = client.post(url)
    again = client.post("/api/v1/players/ADARSXH1/analysis").json()

    assert response.status_code == 202
    body = response.json()
    assert (body["job_type"], body["status"], body["created"]) == (
        "analyse_player", "queued", True,
    )  # fmt: skip
    assert response.headers["location"] == f"/api/v1/jobs/{body['job_id']}"
    assert (again["job_id"], again["created"]) == (body["job_id"], False)
    assert client.get(url).json() == {
        "total_games": 3, "analysed_games": 1, "queued": 0, "running": 0, "expanding": True,
    }  # fmt: skip

    me = client.get("/api/v1/me").json()["user_id"]
    queue_all_for_analysis(platform="chesscom", username="adarsxh1", engine=FakeEngine(),
                           session_factory=session_factory, requested_by=me)  # fmt: skip
    assert client.get(url).json()["queued"] == 2

    stopped = client.delete(url)
    assert (stopped.status_code, stopped.json()) == (200, {"cancelled": 2})
    assert client.get(url).json() == {
        "total_games": 3, "analysed_games": 1, "queued": 0, "running": 0, "expanding": False,
    }  # fmt: skip
    assert client.get(f"/api/v1/jobs/{body['job_id']}").json()["status"] == "cancelled"


@pytest.mark.parametrize("method", ["get", "post", "delete"])
def test_analyse_all_of_an_unknown_player_is_404(client: TestClient, method: str) -> None:
    response = client.request(method, "/api/v1/players/nobody_here/analysis")
    assert response.status_code == 404


def test_a_game_never_analysed_is_404_with_a_hint(client: TestClient, session_factory) -> None:
    game_id = store_game(session_factory)
    response = client.get(f"/api/v1/games/{game_id}/analysis")
    assert response.status_code == 404
    assert "POST to this URL" in response.json()["detail"]


def test_analysis_with_evaluations_and_labels(client: TestClient, session_factory) -> None:
    game_id = store_game(session_factory)
    analyse_game(game_id, engine=FakeEngine(), session_factory=session_factory)

    body = client.get(f"/api/v1/games/{game_id}/analysis").json()

    assert (body["status"], body["fresh"], body["error"], body["classifier_version"]) == (
        "succeeded", True, None, CLASSIFIER_VERSION,
    )  # fmt: skip
    assert (body["engine"]["name"], body["engine"]["nodes_per_position"]) == ("fake", 1000)
    assert [p["ply"] for p in body["positions"]] == [0, 1, 2, 3, 4]
    mate = body["positions"][-1]
    assert (mate["mate_in"], mate["score_cp"], mate["best_move_uci"], mate["pv_uci"]) == (
        0, None, None, [],
    )  # fmt: skip
    assert [(m["ply"], m["color"], m["san"]) for m in body["moves"]] == [
        (1, "white", "f3"), (2, "black", "e5"), (3, "white", "g4"), (4, "black", "Qh4#"),
    ]  # fmt: skip
    expected = {
        side: str(round(Decimal(game_accuracy(
            float(m["win_loss"]) for m in body["moves"]
            if m["color"] == side and m["label"] != "forced"
        )), 1))
        for side in ("white", "black")
    }  # fmt: skip
    assert body["accuracy"] == expected
    labels = {"forced", "best", "excellent", "good", "inaccuracy", "mistake", "blunder"}
    assert all(m["label"] in labels and float(m["win_loss"]) >= 0 for m in body["moves"])


def test_a_failed_reanalysis_hides_rows_and_shows_the_error(
    client: TestClient, session_factory
) -> None:
    game_id = store_game(session_factory)
    analyse_game(game_id, engine=FakeEngine(), session_factory=session_factory)
    with session_factory.begin() as session:  # the platform corrected the game's moves
        session.get(Game, game_id).moves_hash = "re-processed"
    with pytest.raises(EngineError):
        analyse_game(game_id, engine=FakeEngine(fail_after=0), session_factory=session_factory)

    body = client.get(f"/api/v1/games/{game_id}/analysis").json()

    assert (body["status"], body["fresh"]) == ("failed", True)
    assert "fake engine crashed" in body["error"]
    assert (body["positions"], body["moves"], body["classifier_version"]) == ([], [], None)
    assert body["accuracy"] == {}


def test_a_fresh_analysis_is_preferred_over_a_newer_failed_one(
    client: TestClient, session_factory
) -> None:
    game_id = store_game(session_factory)
    good = analyse_game(game_id, engine=FakeEngine(), session_factory=session_factory)
    other_config = FakeEngine(fail_after=0, settings=replace(FakeEngine().settings, hash_mb=1))
    with pytest.raises(EngineError):
        analyse_game(game_id, engine=other_config, session_factory=session_factory)

    body = client.get(f"/api/v1/games/{game_id}/analysis").json()

    assert (body["analysis_id"], body["status"]) == (good.analysis_id, "succeeded")


# ------------------------------------------------------------------ stats ---


def test_stats_overview(client: TestClient, session_factory) -> None:
    add_game(session_factory, minutes_ago=1)
    add_game(session_factory, minutes_ago=2, me_white=False)
    add_game(session_factory, minutes_ago=3, time_class=TimeClass.BLITZ)

    body = client.get("/api/v1/players/adarsxh1/stats/overview").json()
    rapid = client.get("/api/v1/players/adarsxh1/stats/overview?time_class=rapid").json()

    assert body["total"] == {"games": 3, "wins": 2, "draws": 0, "losses": 1,
                             "score_percent": "66.7"}  # fmt: skip
    assert set(body["by_time_class"]) == {"rapid", "blitz"}
    assert (body["by_color"]["white"]["games"], body["by_color"]["black"]["games"]) == (2, 1)
    assert rapid["total"]["games"] == 2


def test_stats_date_filters(client: TestClient, session_factory) -> None:
    add_game(session_factory, minutes_ago=60 * 24 * 3)  # 2026-10-29
    add_game(session_factory, minutes_ago=1)  # 2026-10-31

    def games(query: str) -> int:
        url = f"/api/v1/players/adarsxh1/stats/overview?{query}"
        return client.get(url).json()["total"]["games"]

    assert games("since=2026-10-30") == 1
    assert games("until=2026-10-29") == 1
    assert games("since=2026-10-29&until=2026-10-31") == 2


@pytest.mark.parametrize(
    "query", ["since=2026-11-02&until=2026-11-01", "time_class=hyperbullet", "since=yesterday"]
)
def test_invalid_stats_filters_are_422(client: TestClient, session_factory, query) -> None:
    add_game(session_factory, minutes_ago=1)
    assert client.get(f"/api/v1/players/adarsxh1/stats/overview?{query}").status_code == 422


@pytest.mark.parametrize(
    "view",
    [
        "overview",
        "rating-history",
        "openings",
        "accuracy",
        "accuracy-by-month",
        "weaknesses",
        "time",
    ],  # fmt: skip
)
def test_stats_of_an_unknown_player_are_404(client: TestClient, view: str) -> None:
    assert client.get(f"/api/v1/players/nobody_here/stats/{view}").status_code == 404


def test_stats_rating_history_and_openings(client: TestClient, session_factory) -> None:
    add_game(session_factory, minutes_ago=1, source_opening_name="Scotch Game 3...d6")
    add_game(session_factory, minutes_ago=2, source_opening_name="Scotch Game")

    history = client.get("/api/v1/players/adarsxh1/stats/rating-history").json()
    families = client.get("/api/v1/players/adarsxh1/stats/openings").json()
    names = client.get("/api/v1/players/adarsxh1/stats/openings?group_by=name&limit=1").json()

    assert history == [
        {"platform": "chesscom", "time_class": "rapid", "day": "2026-10-31", "rating": 1500,
         "games": 2}
    ]  # fmt: skip
    assert [(o["opening"], o["color"], o["games"]) for o in families] == [
        ("Scotch Game", "white", 2)
    ]
    assert len(names) == 1


def test_stats_accuracy_with_coverage(client: TestClient, session_factory) -> None:
    analysed = add_game(session_factory, minutes_ago=1)
    add_game(session_factory, minutes_ago=2)
    analyse_game(analysed, engine=FakeEngine(), session_factory=session_factory)

    body = client.get("/api/v1/players/adarsxh1/stats/accuracy").json()

    assert body["coverage"] == {"analysed_games": 1, "total_games": 2, "percent": "50.0"}
    (game,) = body["games"]
    assert (game["game_id"], game["color"], game["moves"]) == (analysed, "white", 1)
    assert 0 <= float(game["accuracy"]) <= 100
    assert body["summary"]["accuracy"] == game["accuracy"]


def test_stats_accuracy_by_month(client: TestClient, session_factory) -> None:
    analysed = add_game(session_factory, minutes_ago=1)  # both on 31 Oct 2026, UTC
    add_game(session_factory, minutes_ago=2)
    analyse_game(analysed, engine=FakeEngine(), session_factory=session_factory)
    overall = client.get("/api/v1/players/adarsxh1/stats/accuracy").json()["summary"]

    (month,) = client.get("/api/v1/players/adarsxh1/stats/accuracy-by-month").json()

    assert (month["month"], month["total_games"], month["analysed_games"], month["percent"]) == (
        "2026-10-01", 2, 1, "50.0",
    )  # fmt: skip
    assert month["accuracy"] == overall["accuracy"]
    assert month["blunders_per_game"] == overall["blunders_per_game"]
    after = client.get("/api/v1/players/adarsxh1/stats/accuracy-by-month?since=2026-11-01")
    assert after.json() == []


def test_stats_weaknesses(client: TestClient, session_factory) -> None:
    add_game(session_factory, minutes_ago=2)  # my first game: no pre-game rating, left out
    analysed = add_game(session_factory, minutes_ago=1)  # opponent 1401 vs my 1500 before
    analyse_game(analysed, engine=FakeEngine(), session_factory=session_factory)

    body = client.get("/api/v1/players/adarsxh1/stats/weaknesses").json()

    assert [r["phase"] for r in body["by_phase"]] == ["opening", "middlegame", "endgame"]
    assert [r["position"] for r in body["by_position"]] == ["winning", "equal", "losing"]
    assert sum(r["moves"] for r in body["by_phase"]) == sum(r["moves"] for r in body["by_position"])
    much_lower = next(r for r in body["by_opponent"] if r["band"] == "much_lower")
    assert (much_lower["games"], much_lower["analysed_games"], much_lower["score_percent"]) == (
        1, 1, "100.0",
    )  # fmt: skip
    assert sum(r["games"] for r in body["by_opponent"]) == 1


def test_stats_time(client: TestClient, session_factory) -> None:
    analysed = add_game(session_factory, minutes_ago=1)  # 1 s per move, never short of time
    # 9 minutes on my first move: 50 s left, under 10 % of 10 minutes.
    slow = (ParsedMove(1, "e4", "e2e4", "fen-1", 50_000, 550_000),)
    add_game(session_factory, minutes_ago=2, moves=slow)
    analyse_game(analysed, engine=FakeEngine(), session_factory=session_factory)

    body = client.get("/api/v1/players/adarsxh1/stats/time").json()

    assert body["coverage"] == {"analysed_games": 1, "total_games": 2, "percent": "50.0"}
    assert [r["clock"] for r in body["by_clock"]] == ["enough_time", "time_trouble"]
    assert [r["moves"] for r in body["by_clock"]] == [1, 0]
    assert [r["moves"] for r in body["by_think_time"]] == [1, 0, 0, 0, 0]
    assert [r["games"] for r in body["games"]] == [1, 1]  # the slow game reached it
    assert (
        client.get("/api/v1/players/adarsxh1/stats/time?time_class=daily").json()["coverage"][
            "total_games"
        ]
        == 0
    )


def test_stats_countries(client: TestClient, session_factory) -> None:
    add_game(session_factory, minutes_ago=1)
    add_game(session_factory, minutes_ago=2)
    with session_factory.begin() as session:
        opponent = GameQueries(session).find_player(platform="chesscom", username="opp1").id
        PlayerRepository(session).set_profile(opponent, country_code="XE")

    body = client.get("/api/v1/players/adarsxh1/stats/countries").json()

    assert body["coverage"] == {"games": 2, "with_country": 1, "not_checked_yet": 1}
    (england,) = body["countries"]
    assert (england["country_code"], england["country"], england["games"]) == ("XE", "England", 1)
    assert england["score_percent"] == "100.0"


def test_stats_moves_lists_a_segment(client: TestClient, session_factory) -> None:
    analysed = add_game(session_factory, minutes_ago=1)
    analyse_game(analysed, engine=FakeEngine(), session_factory=session_factory)
    base = "/api/v1/players/adarsxh1/stats/moves?dimension=phase&bucket=opening"
    totals = {label: client.get(f"{base}&label={label}").json()["total"]
              for label in ("great", "best", "excellent", "good", "inaccuracy", "mistake",
                            "blunder")}  # fmt: skip
    assert sum(totals.values()) == 1  # my one analysed move (the fake engine's game)
    (label,) = [label for label, total in totals.items() if total]
    (move,) = client.get(f"{base}&label={label}").json()["moves"]
    assert (move["game_id"], move["ply"], move["move_number"], move["color"]) == (
        analysed, 1, 1, "white",
    )  # fmt: skip

    for query in ("dimension=phase&bucket=time_trouble&label=blunder",
                  "dimension=colour&bucket=white&label=blunder",
                  "dimension=phase&bucket=opening&label=forced",
                  "dimension=phase&bucket=opening&label=blunder&limit=0"):  # fmt: skip
        response = client.get(f"/api/v1/players/adarsxh1/stats/moves?{query}")
        assert response.status_code == 422, query


def test_move_explanations(client: TestClient, session_factory) -> None:
    game_id = add_game(session_factory, minutes_ago=1)
    unanalysed = add_game(session_factory, minutes_ago=2)
    analyse_game(game_id, engine=FakeEngine(), session_factory=session_factory)

    body = client.get(f"/api/v1/games/{game_id}/moves/1/explanation").json()

    assert (body["game_id"], body["ply"]) == (game_id, 1)
    assert body["label"] in ("great", "best", "excellent", "good", "inaccuracy", "mistake",
                             "blunder")  # fmt: skip
    assert body["headline"] and isinstance(body["details"], list)
    for url in (f"/api/v1/games/{game_id}/moves/99/explanation",  # no such move
                f"/api/v1/games/{game_id}/moves/0/explanation",
                f"/api/v1/games/{unanalysed}/moves/1/explanation",  # not analysed
                "/api/v1/games/999999/moves/1/explanation"):  # fmt: skip
        assert client.get(url).status_code == 404, url


def test_stats_explorer(client: TestClient, session_factory) -> None:
    add_game(session_factory, minutes_ago=1)  # 1.e4 e5 as White
    base = "/api/v1/players/adarsxh1/stats/explorer?color=white"
    start = client.get(base).json()
    assert [(m["san"], m["games"]) for m in start["next"]] == [("e4", 1)]
    after = client.get(f"{base}&moves=e2e4").json()
    assert (after["your_turn"], after["next"][0]["san"]) == (False, "e5")
    assert client.get(f"{base}&moves=e2e5").status_code == 422
    assert client.get("/api/v1/players/adarsxh1/stats/explorer?color=red").status_code == 422


def test_business_endpoints_are_versioned_health_is_not(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert "/health" in paths
    assert all(p.startswith("/api/v1/") for p in paths if not p.startswith("/health"))


# ------------------------------------------------- per-user limits (ADR-052) ---


def sign_up(app_client: TestClient, email: str) -> TestClient:
    response = app_client.post(
        "/api/v1/auth/register", json={"email": email, "password": "a long password"}
    )
    assert response.status_code == 201, response.text
    app_client.headers["Authorization"] = f"Bearer {response.json()['token']}"
    return app_client


@pytest.fixture
def limited(make_settings, session_factory, profiles) -> Iterator[tuple[TestClient, TestClient]]:
    """Two signed-in users of an app with small limits."""
    settings = make_settings(
        quota_syncs_per_day=2,
        quota_game_analyses_per_day=1,
        quota_analyse_all_per_day=1,
        max_linked_players=1,
    )
    app = create_app(settings)
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    app.dependency_overrides[get_profile_fetcher] = lambda: profiles
    with TestClient(app) as alice, TestClient(app) as bob:
        yield sign_up(alice, "alice@example.test"), sign_up(bob, "bob@example.test")


def sync(user: TestClient, username: str):
    return user.post(f"/api/v1/players/{username}/sync")


def test_a_job_is_visible_only_to_the_user_who_started_it(limited) -> None:
    alice, bob = limited
    job_id = sync(alice, "someone").json()["job_id"]

    again = sync(bob, "SOMEONE").json()  # joins Alice's queued sync

    assert (again["job_id"], again["created"]) == (job_id, False)
    assert "requested_by" not in again["payload"]
    assert alice.get(f"/api/v1/jobs/{job_id}").status_code == 200
    assert bob.get(f"/api/v1/jobs/{job_id}").status_code == 404


def test_asking_for_queued_system_work_hands_you_that_job(limited, session_factory) -> None:
    """The analysis a sync queued has no requester; asking for it returns that job, and you
    must be able to follow it (an e2e race found this)."""
    alice, _ = limited
    game_id = add_game(session_factory, minutes_ago=1)
    with session_factory.begin() as session:
        job, _ = JobRepository(session).enqueue(
            "analyse_game", {"game_id": game_id}, dedup_key=_analyse_key(game_id)
        )
        system_job = job.id

    response = alice.post(f"/api/v1/games/{game_id}/analysis")

    assert (response.json()["job_id"], response.json()["created"]) == (system_job, False)
    assert alice.get(f"/api/v1/jobs/{system_job}").status_code == 200


def test_syncs_are_limited_per_user_per_day(limited) -> None:
    alice, bob = limited
    assert sync(alice, "first").status_code == 202
    assert sync(alice, "second").status_code == 202
    assert sync(alice, "first").status_code == 202  # already queued: costs nothing

    refused = sync(alice, "third")

    assert refused.status_code == 429
    assert refused.json()["detail"].startswith("daily limit reached: 2 syncs per 24 hours")
    assert 0 < int(refused.headers["retry-after"]) <= 24 * 3600 + 1
    assert sync(bob, "third").status_code == 202  # Bob has his own limit


def test_game_analyses_are_limited_per_user_per_day(limited, session_factory) -> None:
    alice, _ = limited
    first, second = (
        add_game(session_factory, minutes_ago=1),
        add_game(session_factory, minutes_ago=2),
    )
    assert alice.post(f"/api/v1/games/{first}/analysis").status_code == 202
    assert alice.post(f"/api/v1/games/{second}/analysis").status_code == 429


def test_only_the_requester_can_stop_an_analyse_all(limited, session_factory, profiles) -> None:
    alice, bob = limited
    for n in (1, 2, 3):
        add_game(session_factory, minutes_ago=n)
    own(alice, profiles, "chesscom", "Adarsxh1")
    url = "/api/v1/players/adarsxh1/analysis"
    assert alice.post(url).status_code == 202
    assert alice.post("/api/v1/players/adarsxh1/analysis?platform=chesscom").status_code == 202
    me = alice.get("/api/v1/me").json()["user_id"]
    queue_all_for_analysis(platform="chesscom", username="adarsxh1", engine=FakeEngine(),
                           session_factory=session_factory, requested_by=me)  # fmt: skip

    assert bob.delete(url).json() == {"cancelled": 0}
    assert bob.get(url).json()["queued"] == 3
    assert alice.delete(url).json() == {"cancelled": 3}


def test_analyse_all_queues_at_most_max_games(session_factory) -> None:
    for n in (1, 2, 3):
        add_game(session_factory, minutes_ago=n)
    queued = queue_all_for_analysis(platform="chesscom", username="adarsxh1", engine=FakeEngine(),
                                    session_factory=session_factory, max_games=2)  # fmt: skip
    assert queued is not None and len(queued) == 2


def test_linked_accounts_are_limited_per_user(limited) -> None:
    alice, _ = limited
    link = {"platform": "chesscom", "username": "first"}
    assert alice.post("/api/v1/me/players", json=link).status_code == 201
    assert alice.post("/api/v1/me/players", json=link).status_code == 201  # same one: fine
    refused = alice.post("/api/v1/me/players", json={"platform": "lichess", "username": "other"})
    assert refused.status_code == 409


def test_production_hides_the_api_docs(make_settings, session_factory) -> None:
    app = create_app(make_settings(env="production"))
    with TestClient(app) as anonymous:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert anonymous.get(path).status_code == 404
