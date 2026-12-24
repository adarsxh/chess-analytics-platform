"""Helpers for ownership claims (ADR-054) in tests: no real platform is ever called."""

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.ingestion.base import PlayerNotFoundError
from chess_analytics.storage.repositories.claims import ClaimRepository
from chess_analytics.storage.repositories.players import PlayerRepository


class FakeProfiles:
    """Stands in for the platforms' public profiles: `set` what a profile says."""

    def __init__(self) -> None:
        self.payloads: dict[tuple[str, str], dict[str, Any]] = {}
        self.fetched: list[tuple[str, str]] = []

    def set(self, platform: str, username: str, payload: dict[str, Any]) -> None:
        self.payloads[(platform, username.lower())] = payload

    def put_code(self, platform: str, username: str, code: str) -> None:
        field = {"location": f"Pune · {code}"}
        self.set(platform, username, field if platform == "chesscom" else {"profile": field})

    def __call__(self, platform: str, username: str) -> dict[str, Any]:
        self.fetched.append((platform, username))
        try:
            return self.payloads[(platform, username.lower())]
        except KeyError:
            raise PlayerNotFoundError(username) from None


def own(api: TestClient, profiles: FakeProfiles, platform: str, username: str) -> None:
    """Go through the real claim flow: get a code, 'put it in the profile', check."""
    started = api.post("/api/v1/me/claims", json={"platform": platform, "username": username})
    assert started.status_code == 201, started.text
    profiles.put_code(platform, username, started.json()["code"])
    checked = api.post(f"/api/v1/me/claims/{started.json()['claim_id']}/check")
    assert checked.json()["status"] == "verified", checked.text


def verified_claim(
    session_factory: sessionmaker[Session], user_id: int, platform: str, username: str
) -> None:
    """A verified claim written directly (for service-level tests)."""
    with session_factory.begin() as session:
        player = PlayerRepository(session).resolve_from_profile(
            platform=platform, username=username, platform_player_id=None
        )
        claims = ClaimRepository(session)
        claim = claims.add(user_id=user_id, player_id=player.id, code="KV-TEST",
                           expires_at=datetime.now(UTC) + timedelta(hours=1))  # fmt: skip
        claim.status, claim.verified_at = "verified", datetime.now(UTC)
