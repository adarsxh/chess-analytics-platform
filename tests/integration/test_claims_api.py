"""Proving you own a chess account (ADR-054): saved is not owned; a one-time code in the
public profile verifies; only owners get "Analyse all" and the combined stats."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from chess_analytics.api.app import create_app
from chess_analytics.api.dependencies import get_profile_fetcher, get_session_factory
from chess_analytics.ingestion.base import SourceUnavailableError
from chess_analytics.services import claims
from chess_analytics.storage.repositories.users import UserRepository

from .factories import store_game
from .ownership import FakeProfiles, own

pytestmark = pytest.mark.integration

CLAIMS = "/api/v1/me/claims"


@pytest.fixture
def profiles() -> FakeProfiles:
    return FakeProfiles()


def sign_up(client: TestClient, email: str) -> TestClient:
    response = client.post(
        "/api/v1/auth/register", json={"email": email, "password": "a long password"}
    )
    assert response.status_code == 201, response.text
    client.headers["Authorization"] = f"Bearer {response.json()['token']}"
    return client


@pytest.fixture
def users(make_settings, session_factory, profiles) -> Iterator[tuple[TestClient, TestClient]]:
    app = create_app(make_settings())
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    app.dependency_overrides[get_profile_fetcher] = lambda: profiles
    with TestClient(app) as alice, TestClient(app) as bob:
        yield sign_up(alice, "alice@example.test"), sign_up(bob, "bob@example.test")


def start(user: TestClient, platform: str = "chesscom", username: str = "Someone") -> dict:
    response = user.post(CLAIMS, json={"platform": platform, "username": username})
    assert response.status_code == 201, response.text
    return response.json()


def accounts(user: TestClient) -> list[tuple[str, bool]]:
    return [(p["username"], p["verified"]) for p in user.get("/api/v1/me").json()["players"]]


def test_a_claim_gives_a_code_and_saves_the_account(users) -> None:
    alice, _ = users
    claim = start(alice)
    assert claim["status"] == "pending"
    assert claim["code"].startswith("KV-") and len(claim["code"]) == 11
    assert claim["fields"] == ["Location", "Name"]
    assert accounts(alice) == [("Someone", False)]  # saved, not owned
    assert start(alice)["claim_id"] == claim["claim_id"]  # asking again: the same claim


def test_the_code_in_the_profile_verifies(users, profiles) -> None:
    alice, _ = users
    claim = start(alice)
    profiles.put_code("chesscom", "someone", claim["code"].lower())  # case doesn't matter

    checked = alice.post(f"{CLAIMS}/{claim['claim_id']}/check").json()

    assert (checked["status"], checked["found"], checked["code"]) == ("verified", True, None)
    assert accounts(alice) == [("Someone", True)]
    assert [c["status"] for c in alice.get(CLAIMS).json()] == ["verified"]


def test_without_the_code_it_stays_pending_and_checks_are_spaced(users, profiles) -> None:
    alice, _ = users
    claim = start(alice)
    profiles.set("chesscom", "someone", {"location": "Pune"})
    url = f"{CLAIMS}/{claim['claim_id']}/check"

    first = alice.post(url).json()
    again = alice.post(url)

    assert (first["status"], first["found"]) == ("pending", False)
    assert again.status_code == 429 and int(again.headers["retry-after"]) <= 21
    assert len(profiles.fetched) == 1  # the early retry never reached the platform


def test_another_users_claim_does_not_exist_for_you(users) -> None:
    alice, bob = users
    claim_id = start(alice)["claim_id"]
    assert bob.post(f"{CLAIMS}/{claim_id}/check").status_code == 404
    assert bob.delete(f"{CLAIMS}/{claim_id}").status_code == 404
    assert bob.get(CLAIMS).json() == []


def test_the_newest_proof_of_control_wins(users, profiles) -> None:
    alice, bob = users
    own(alice, profiles, "chesscom", "Someone")
    own(bob, profiles, "chesscom", "Someone")  # Bob controls the profile now
    assert accounts(alice) == [("Someone", False)]
    assert accounts(bob) == [("Someone", True)]


def test_platform_answers(users, profiles) -> None:
    alice, _ = users
    unknown = alice.post(f"{CLAIMS}/{start(alice, username='ghost')['claim_id']}/check")
    assert unknown.status_code == 404

    def down(platform: str, username: str) -> dict:
        raise SourceUnavailableError("503")

    alice.app.dependency_overrides[get_profile_fetcher] = lambda: down  # type: ignore[attr-defined]
    outage = alice.post(f"{CLAIMS}/{start(alice, username='other')['claim_id']}/check")
    assert outage.status_code == 503


def test_lichess_reads_location_or_biography(users, profiles) -> None:
    alice, _ = users
    claim = start(alice, "lichess", "someone")
    assert claim["fields"] == ["Location", "Biography"]
    profiles.set("lichess", "someone", {"profile": {"bio": f"hi! {claim['code']}"}})
    assert alice.post(f"{CLAIMS}/{claim['claim_id']}/check").json()["status"] == "verified"


def test_giving_up_keeps_the_account_saved(users, profiles) -> None:
    alice, _ = users
    own(alice, profiles, "chesscom", "Someone")
    claim_id = alice.get(CLAIMS).json()[0]["claim_id"]
    assert alice.delete(f"{CLAIMS}/{claim_id}").status_code == 204
    assert accounts(alice) == [("Someone", False)]


def test_unlinking_ends_ownership(users, profiles) -> None:
    alice, _ = users
    own(alice, profiles, "chesscom", "Someone")
    assert alice.delete("/api/v1/me/players/chesscom/Someone").status_code == 204
    assert alice.get(CLAIMS).json() == []


def test_open_verifications_are_limited(users) -> None:
    alice, _ = users
    for n in range(claims.MAX_PENDING):
        start(alice, username=f"acct{n}")
    refused = alice.post(CLAIMS, json={"platform": "chesscom", "username": "onemore"})
    assert refused.status_code == 409


def test_analyse_all_is_for_owners_only(users, profiles, session_factory) -> None:
    alice, _ = users
    store_game(session_factory)  # a game of "Adarsxh1"
    alice.post("/api/v1/me/players", json={"platform": "chesscom", "username": "Adarsxh1"})
    refused = alice.post("/api/v1/players/Adarsxh1/analysis")
    assert refused.status_code == 403
    assert refused.json()["detail"].startswith("verify that this account is yours")

    own(alice, profiles, "chesscom", "Adarsxh1")
    assert alice.post("/api/v1/players/Adarsxh1/analysis").status_code == 202


# ----------------------------------------------------- service: time-based ---


def a_user(session_factory) -> int:
    with session_factory.begin() as session:
        return UserRepository(session).add(email="t@example.test", password_hash="x").id


def test_an_expired_code_is_refused_then_replaced(session_factory, profiles) -> None:
    user_id = a_user(session_factory)
    t0 = datetime.now(UTC)
    first = claims.start_claim(session_factory, user_id=user_id, platform="chesscom",
                               username="someone", now=t0)  # fmt: skip
    later = t0 + timedelta(hours=claims.CLAIM_HOURS)
    profiles.put_code("chesscom", "someone", first.code or "")

    with pytest.raises(claims.ClaimExpiredError):
        claims.check_claim(session_factory, user_id=user_id, claim_id=first.claim_id,
                           fetch_profile=profiles, now=later)  # fmt: skip
    second = claims.start_claim(session_factory, user_id=user_id, platform="chesscom",
                                username="someone", now=later)  # fmt: skip
    assert second.claim_id != first.claim_id and second.code != first.code


def test_checks_can_be_repeated_after_the_spacing(session_factory, profiles) -> None:
    user_id = a_user(session_factory)
    t0 = datetime.now(UTC)
    claim = claims.start_claim(session_factory, user_id=user_id, platform="chesscom",
                               username="someone", now=t0)  # fmt: skip
    profiles.set("chesscom", "someone", {"location": ""})
    claims.check_claim(session_factory, user_id=user_id, claim_id=claim.claim_id,
                       fetch_profile=profiles, now=t0)  # fmt: skip
    profiles.put_code("chesscom", "someone", claim.code or "")
    view = claims.check_claim(session_factory, user_id=user_id, claim_id=claim.claim_id,
                              fetch_profile=profiles, now=t0 + claims.CHECK_SPACING)  # fmt: skip
    assert view.status == "verified"


@pytest.mark.parametrize(
    ("platform", "payload", "found"),
    [
        ("chesscom", {"location": "KV-ABCD2345"}, True),
        ("chesscom", {"name": "Me KV-ABCD2345"}, True),
        ("chesscom", {"location": "KV-ABCD"}, False),
        ("chesscom", {"bio": "KV-ABCD2345"}, False),  # not a field we read on Chess.com
        ("lichess", {"profile": {"location": "kv-abcd2345"}}, True),
        ("lichess", {"disabled": True, "profile": {"bio": "KV-ABCD2345"}}, False),
        ("lichess", {}, False),
    ],
)
def test_where_the_code_is_looked_for(platform, payload, found) -> None:
    assert claims.code_in_profile(platform, payload, "KV-ABCD2345") is found
