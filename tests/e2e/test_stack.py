"""End-to-end: drive the running docker compose stack over HTTP, like a real client.

    API → ops.jobs → worker container → stub Chess.com / Lichess → raw → core → API
                                      → Stockfish (real, in the image) → analysis → API

Needs the e2e stack running (see tests/e2e/compose.yaml); excluded from normal runs.
    uv run pytest -m e2e
"""

import os
import time

import httpx2
import pytest

pytestmark = pytest.mark.e2e

API = os.environ.get("CHESS_E2E_API_URL", "http://127.0.0.1:18000")  # tests/e2e/compose.yaml
WEB = os.environ.get("CHESS_E2E_WEB_URL", "http://127.0.0.1:13000")
PLAYER = "e2e_player"  # served by tests/e2e/stub_chesscom.py
LICHESS_PLAYER = "e2e_lichess"  # served by tests/e2e/stub_lichess.py
STUBS = {  # tests/e2e/compose.yaml: where a test edits a profile, as its owner would
    "chesscom": os.environ.get("CHESS_E2E_CHESSCOM_STUB_URL", "http://127.0.0.1:18081"),
    "lichess": os.environ.get("CHESS_E2E_LICHESS_STUB_URL", "http://127.0.0.1:18082"),
}
JOB_TIMEOUT_SECONDS = 60


@pytest.fixture(scope="module")
def api() -> httpx2.Client:
    with httpx2.Client(base_url=API, timeout=10) as client:
        deadline = time.monotonic() + 60
        while client.get("/health/ready").status_code != 200:
            assert time.monotonic() < deadline, "API never became ready"
            time.sleep(1)
        client.headers["Authorization"] = f"Bearer {sign_in(client)}"
        yield client


def sign_in(client: httpx2.Client) -> str:
    """Register the e2e user, or sign in if an earlier run on this stack already did."""
    credentials = {"email": "e2e@example.test", "password": "e2e password 123"}
    response = client.post("/api/v1/auth/register", json=credentials)
    if response.status_code == 409:
        response = client.post("/api/v1/auth/login", json=credentials)
    assert response.status_code in (200, 201), response.text
    return response.json()["token"]


def wait_for_job(api: httpx2.Client, job_id: int) -> dict:
    deadline = time.monotonic() + JOB_TIMEOUT_SECONDS
    while True:
        job = api.get(f"/api/v1/jobs/{job_id}").json()
        if job["status"] in ("succeeded", "failed"):
            return job
        assert time.monotonic() < deadline, f"job still {job['status']} after timeout: {job}"
        time.sleep(0.5)


def own(api: httpx2.Client, platform: str, username: str) -> None:
    """Verify the e2e user owns an account (ADR-054): code → stub profile → check."""
    claim = api.post("/api/v1/me/claims", json={"platform": platform, "username": username})
    assert claim.status_code == 201, claim.text
    if claim.json()["status"] == "verified":
        return  # an earlier run on this stack
    field = {"location": claim.json()["code"]}
    edit = httpx2.put(
        f"{STUBS[platform]}/_e2e/profile/{username.lower()}",
        json=field if platform == "chesscom" else {"profile": field},
        timeout=10,
    )
    assert edit.status_code == 204, edit.text
    checked = api.post(f"/api/v1/me/claims/{claim.json()['claim_id']}/check")
    assert checked.json()["status"] == "verified", checked.text


def request_sync(api: httpx2.Client, username: str, platform: str = "chesscom") -> int:
    response = api.post(f"/api/v1/players/{username}/sync", params={"platform": platform})
    assert response.status_code == 202, response.text
    return response.json()["job_id"]


def test_sync_through_the_whole_stack(api: httpx2.Client) -> None:
    job = wait_for_job(api, request_sync(api, PLAYER))
    assert job["status"] == "succeeded", job

    player = api.get(f"/api/v1/players/{PLAYER}").json()
    assert player["tracked"] and player["last_synced_at"]
    assert player["record"] == {"games": 2, "wins": 2, "losses": 0, "draws": 0}

    games = api.get(f"/api/v1/players/{PLAYER}/games").json()
    assert games["total"] == 2
    newest = games["items"][0]
    assert (newest["color"], newest["outcome"], newest["opponent_username"]) == (
        "white", "win", "opponent_two",
    )  # fmt: skip

    detail = api.get(f"/api/v1/games/{newest['game_id']}").json()
    assert [m["san"] for m in detail["moves"]][-1] == "Qxf7#"


def test_synced_games_are_analysed_with_stockfish(api: httpx2.Client) -> None:
    # The sync above queued both games for background analysis. Asking again returns that
    # job (moved ahead) or, if it already finished, a new one that finds nothing to do.
    games = api.get(f"/api/v1/players/{PLAYER}/games").json()["items"]
    for game in games:
        response = api.post(f"/api/v1/games/{game['game_id']}/analysis")
        assert response.status_code == 202, response.text
        job = wait_for_job(api, response.json()["job_id"])
        assert job["status"] == "succeeded", job

        analysis = api.get(f"/api/v1/games/{game['game_id']}/analysis").json()
        assert (analysis["status"], analysis["fresh"]) == ("succeeded", True)
        assert (analysis["engine"]["name"], analysis["engine"]["version"]) == ("stockfish", "19")
        assert analysis["engine"]["nodes_per_position"] == 20_000
        assert len(analysis["positions"]) == game["ply_count"] + 1
        assert len(analysis["moves"]) == game["ply_count"]

    newest = api.get(f"/api/v1/games/{games[0]['game_id']}/analysis").json()
    assert newest["positions"][-1]["mate_in"] == 0  # ends in Qxf7#: Black is mated
    assert newest["moves"][-1]["san"] == "Qxf7#"


def test_analyse_all_through_the_worker(api: httpx2.Client) -> None:
    # Both games are analysed above, so the worker's expansion finds nothing left to queue.
    own(api, "chesscom", PLAYER)
    response = api.post(f"/api/v1/players/{PLAYER}/analysis")
    assert response.status_code == 202, response.text
    job = wait_for_job(api, response.json()["job_id"])
    assert (job["job_type"], job["status"]) == ("analyse_player", "succeeded"), job

    progress = api.get(f"/api/v1/players/{PLAYER}/analysis").json()
    assert progress == {
        "total_games": 2, "analysed_games": 2, "queued": 0, "running": 0, "expanding": False,
    }  # fmt: skip
    assert api.delete(f"/api/v1/players/{PLAYER}/analysis").json() == {"cancelled": 0}


def test_opponent_countries_are_fetched_after_the_sync(api: httpx2.Client) -> None:
    # The sync queued an enrich_players job: opponent_one has a profile (India),
    # opponent_two answers 404 (checked, no country).
    deadline = time.monotonic() + 60
    while True:
        body = api.get(f"/api/v1/players/{PLAYER}/stats/countries").json()
        if body["coverage"]["not_checked_yet"] == 0:
            break
        assert time.monotonic() < deadline, f"profiles still not fetched: {body}"
        time.sleep(0.5)
    assert body["coverage"] == {"games": 2, "with_country": 1, "not_checked_yet": 0}
    assert [(c["country_code"], c["country"], c["games"]) for c in body["countries"]] == [
        ("IN", "India", 1)
    ]


def test_second_sync_is_idempotent(api: httpx2.Client) -> None:
    job = wait_for_job(api, request_sync(api, PLAYER))  # stub answers 304 this time
    assert job["status"] == "succeeded", job
    assert api.get(f"/api/v1/players/{PLAYER}/games").json()["total"] == 2  # no duplicates


def test_unknown_player_fails_permanently_without_retries(api: httpx2.Client) -> None:
    job = wait_for_job(api, request_sync(api, "no_such_player"))
    assert (job["status"], job["attempts"]) == ("failed", 1)
    assert "PermanentJobError: player not found" in job["last_error"]


def test_lichess_sync_through_the_whole_stack(api: httpx2.Client) -> None:
    lichess = {"platform": "lichess"}
    job = wait_for_job(api, request_sync(api, LICHESS_PLAYER, "lichess"))
    assert job["status"] == "succeeded", job

    player = api.get(f"/api/v1/players/{LICHESS_PLAYER}", params=lichess).json()
    assert player["record"] == {"games": 1, "wins": 1, "losses": 0, "draws": 0}
    games = api.get(f"/api/v1/players/{LICHESS_PLAYER}/games", params=lichess).json()
    (game,) = games["items"]
    assert (game["color"], game["opponent_username"]) == ("black", "Lichess_Opponent")
    detail = api.get(f"/api/v1/games/{game['game_id']}").json()
    assert (detail["platform"], detail["url"]) == ("lichess", "https://lichess.org/e2eLich1")

    # Separate accounts: the same name on Chess.com is a different (unknown) player.
    assert api.get(f"/api/v1/players/{LICHESS_PLAYER}").status_code == 404


def test_lichess_opponent_countries_are_fetched(api: httpx2.Client) -> None:
    deadline = time.monotonic() + 60
    path = f"/api/v1/players/{LICHESS_PLAYER}/stats/countries"
    while True:
        body = api.get(path, params={"platform": "lichess"}).json()
        if body["coverage"]["not_checked_yet"] == 0:
            break
        assert time.monotonic() < deadline, f"profiles still not fetched: {body}"
        time.sleep(0.5)
    assert [(c["country_code"], c["games"]) for c in body["countries"]] == [("DE", 1)]


def test_second_lichess_sync_is_idempotent(api: httpx2.Client) -> None:
    job = wait_for_job(api, request_sync(api, LICHESS_PLAYER, "lichess"))
    assert job["status"] == "succeeded", job
    games = api.get(f"/api/v1/players/{LICHESS_PLAYER}/games", params={"platform": "lichess"})
    assert games.json()["total"] == 1


def test_signed_out_requests_are_refused(api: httpx2.Client) -> None:
    assert httpx2.get(f"{API}/api/v1/players/{PLAYER}", timeout=10).status_code == 401


def test_linking_an_account_queues_its_sync(api: httpx2.Client) -> None:
    body = {"platform": "lichess", "username": LICHESS_PLAYER}
    linked = api.post("/api/v1/me/players", json=body)
    assert linked.status_code == 201, linked.text
    assert wait_for_job(api, linked.json()["sync_job_id"])["status"] == "succeeded"
    me = api.get("/api/v1/me").json()
    assert ("lichess", "E2E_Lichess") in [(p["platform"], p["username"]) for p in me["players"]]


def test_combined_stats_cover_both_platforms(api: httpx2.Client) -> None:
    own(api, "chesscom", PLAYER)
    own(api, "lichess", LICHESS_PLAYER)
    total = api.get("/api/v1/me/stats/overview").json()["total"]
    assert total["games"] == 3  # 2 on Chess.com + 1 on Lichess
    history = api.get("/api/v1/me/stats/rating-history").json()
    assert {point["platform"] for point in history} == {"chesscom", "lichess"}


def test_web_app_sends_visitors_to_sign_in() -> None:
    with httpx2.Client(base_url=WEB, timeout=10) as web:
        assert web.get("/").headers["location"].endswith("/sign-in")
        page = web.get("/sign-in")
        assert page.status_code == 200
        assert "Chess Analytics" in page.text
