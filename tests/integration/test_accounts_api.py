"""Accounts over HTTP (ADR-039): register, sign in and out, sessions, linked players."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.api.app import create_app
from chess_analytics.api.dependencies import get_session_factory
from chess_analytics.services import accounts
from chess_analytics.services.accounts import token_hash
from chess_analytics.storage.models.app import User, UserSession
from chess_analytics.storage.models.ops import Job

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery"


@pytest.fixture
def api(make_settings, session_factory: sessionmaker[Session]) -> Iterator[TestClient]:
    app = create_app(make_settings())
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    with TestClient(app) as client:
        yield client


def register(api: TestClient, email: str = "me@example.test", password: str = PASSWORD):
    return api.post("/api/v1/auth/register", json={"email": email, "password": password})


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_register_signs_in_and_stores_only_hashes(api, session_factory) -> None:
    response = register(api)

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "me@example.test" and len(body["token"]) >= 40
    with session_factory() as session:
        user = session.scalar(select(User))
        assert user.password_hash.startswith("$argon2id$") and PASSWORD not in user.password_hash
        stored = session.scalar(select(UserSession.token_hash))
        assert stored == token_hash(body["token"]) != body["token"]


def test_email_is_unique_whatever_the_case(api) -> None:
    register(api)
    response = register(api, email="ME@Example.test")
    assert response.status_code == 409


@pytest.mark.parametrize(
    ("email", "password"), [("not-an-email", PASSWORD), ("me@example.test", "short")]
)
def test_invalid_registrations_are_422(api, email: str, password: str) -> None:
    assert register(api, email, password).status_code == 422


def test_login_with_the_right_password_only(api) -> None:
    register(api)
    ok = api.post("/api/v1/auth/login", json={"email": "Me@Example.test", "password": PASSWORD})
    wrong = api.post("/api/v1/auth/login", json={"email": "me@example.test", "password": "x" * 12})
    unknown = api.post(
        "/api/v1/auth/login", json={"email": "who@example.test", "password": PASSWORD}
    )

    assert ok.status_code == 200
    # Same answer for a wrong password and an unknown email: no account discovery.
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "wrong email or password"}


@pytest.mark.parametrize(
    "path", ["/api/v1/me", "/api/v1/players/someone", "/api/v1/jobs/1", "/api/v1/games/1"]
)
def test_everything_else_needs_a_session(api, path: str) -> None:
    missing = api.get(path)
    forged = api.get(path, headers=bearer("not-a-real-token"))
    assert missing.status_code == forged.status_code == 401
    assert missing.headers["www-authenticate"] == "Bearer"


def test_health_stays_open(api) -> None:
    assert api.get("/health").status_code == 200


def test_logout_ends_the_session(api) -> None:
    token = register(api).json()["token"]
    assert api.get("/api/v1/me", headers=bearer(token)).status_code == 200

    assert api.post("/api/v1/auth/logout", headers=bearer(token)).status_code == 204
    assert api.get("/api/v1/me", headers=bearer(token)).status_code == 401


def test_expired_session_is_refused(api, session_factory) -> None:
    token = register(api).json()["token"]
    with session_factory.begin() as session:
        session.execute(update(UserSession).values(expires_at=datetime(2020, 1, 1, tzinfo=UTC)))
    assert api.get("/api/v1/me", headers=bearer(token)).status_code == 401


def test_link_list_and_unlink_players(api, session_factory) -> None:
    headers = bearer(register(api).json()["token"])

    linked = api.post("/api/v1/me/players", headers=headers,
                      json={"platform": "lichess", "username": "Someone"})  # fmt: skip
    api.post("/api/v1/me/players", headers=headers,
             json={"platform": "chesscom", "username": "someone_else"})  # fmt: skip

    assert linked.status_code == 201
    with session_factory() as session:  # the first sync is queued at once
        job = session.get(Job, linked.json()["sync_job_id"])
        assert job.payload == {"platform": "lichess", "username": "Someone"}
    me = api.get("/api/v1/me", headers=headers).json()
    assert [(p["platform"], p["username"]) for p in me["players"]] == [
        ("chesscom", "someone_else"), ("lichess", "Someone"),
    ]  # fmt: skip

    assert api.delete("/api/v1/me/players/lichess/someone", headers=headers).status_code == 204
    assert api.delete("/api/v1/me/players/lichess/someone", headers=headers).status_code == 404
    assert len(api.get("/api/v1/me", headers=headers).json()["players"]) == 1


def test_users_see_only_their_own_links(api) -> None:
    mine = bearer(register(api).json()["token"])
    theirs = bearer(register(api, email="other@example.test").json()["token"])
    api.post("/api/v1/me/players", headers=mine, json={"platform": "lichess", "username": "abc"})

    assert api.get("/api/v1/me", headers=theirs).json()["players"] == []
    assert api.delete("/api/v1/me/players/lichess/abc", headers=theirs).status_code == 404


# ------------------------------------------------------- sign-in limit (ADR-049) ---


@pytest.fixture
def limited_api(make_settings, session_factory: sessionmaker[Session]) -> Iterator[TestClient]:
    app = create_app(make_settings(login_max_failures=3, login_window_minutes=15))
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    with TestClient(app) as client:
        yield client


def login(api: TestClient, email: str = "me@example.test", password: str = PASSWORD):
    return api.post("/api/v1/auth/login", json={"email": email, "password": password})


def test_too_many_wrong_passwords_block_the_email(limited_api) -> None:
    register(limited_api)
    assert [login(limited_api, password="w" * 12).status_code for _ in range(3)] == [401] * 3

    blocked = login(limited_api, email="ME@Example.test")  # the right password, any case
    assert blocked.status_code == 429
    assert 0 < int(blocked.headers["Retry-After"]) <= 15 * 60
    assert blocked.json()["detail"].startswith("too many failed sign-ins for this email")
    # Other emails aren't affected.
    register(limited_api, email="other@example.test")
    assert login(limited_api, email="other@example.test").status_code == 200


def test_unknown_emails_are_limited_the_same_way(limited_api) -> None:
    # Otherwise a 429 for some emails and not others would reveal which have accounts.
    for _ in range(3):
        assert login(limited_api, email="nobody@example.test").status_code == 401
    assert login(limited_api, email="nobody@example.test").status_code == 429


def test_a_successful_sign_in_clears_the_failures(limited_api) -> None:
    register(limited_api)
    for _ in range(2):
        login(limited_api, password="w" * 12)
    assert login(limited_api).status_code == 200
    for _ in range(2):
        assert login(limited_api, password="w" * 12).status_code == 401
    assert login(limited_api).status_code == 200


def test_the_block_ends_when_the_failures_leave_the_window(session_factory) -> None:
    limit = accounts.LoginLimit(max_failures=2, window=timedelta(minutes=15))
    start = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)

    def attempt(password: str, minutes: float) -> str:
        try:
            accounts.login(
                session_factory,
                email="me@example.test",
                password=password,
                session_days=1,
                limit=limit,
                now=start + timedelta(minutes=minutes),
            )
        except accounts.TooManyFailuresError as exc:
            return f"blocked {exc.retry_after_seconds}s"
        except accounts.InvalidCredentialsError:
            return "wrong"
        return "ok"

    accounts.register(session_factory, email="me@example.test", password=PASSWORD, session_days=1)
    assert attempt("w" * 12, 0) == "wrong"
    assert attempt("w" * 12, 5) == "wrong"
    assert attempt(PASSWORD, 10) == "blocked 300s"  # open at minute 15, when the first expires
    assert attempt(PASSWORD, 14.9) == "blocked 6s"
    assert attempt(PASSWORD, 15) == "ok"
