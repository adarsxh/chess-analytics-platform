"""Proving you own a chess account (ADR-054).

Saving a profile (linking it) implies nothing. To claim one, a user asks for a one-time
code, puts it in the account's public profile (Chess.com: Location; Lichess: Location or
Biography), and asks us to check. We read the profile through the platform's public API;
if the code is there, the claim is verified and the user can remove the code again.

Only someone who can edit the profile can do that, so a verified claim is proof of control
*now*: a newer proof on the same account replaces an older one (accounts change hands
rarely, but a stale claim must not lock out the real owner).
"""

import secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.storage.models.app import ProfileClaim
from chess_analytics.storage.models.core import Player
from chess_analytics.storage.repositories.claims import ClaimRepository
from chess_analytics.storage.repositories.players import PlayerRepository
from chess_analytics.storage.repositories.users import UserRepository

log = structlog.get_logger(__name__)

# Reads a profile through the platform's public API: (platform, username) -> payload.
# Raises PlayerNotFoundError / SourceUnavailableError like any GameSource.
ProfileFetcher = Callable[[str, str], Mapping[str, Any]]

CLAIM_HOURS = 48  # Chess.com's API may serve a profile up to a day old
CHECK_SPACING = timedelta(seconds=20)  # between two checks of one claim
MAX_PENDING = 5  # open, unexpired claims per user
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L: easy to copy by hand

# Where the code may be, per platform: paths into the profile payload.
WHERE = {
    "chesscom": ((("location",), "Location"), (("name",), "Name")),
    "lichess": ((("profile", "location"), "Location"), (("profile", "bio"), "Biography")),
}


class ClaimError(Exception):
    pass


class ClaimNotFoundError(ClaimError):
    pass


class ClaimExpiredError(ClaimError):
    pass


class TooManyClaimsError(ClaimError):
    pass


class CheckTooSoonError(ClaimError):
    def __init__(self, retry_after: timedelta) -> None:
        self.retry_after_seconds = max(1, int(retry_after.total_seconds()) + 1)
        super().__init__(f"checked a moment ago: try again in {self.retry_after_seconds} s")


@dataclass(frozen=True, slots=True)
class ClaimView:
    claim_id: int
    platform: str
    username: str
    status: str  # pending | verified
    code: str | None  # only while pending
    fields: tuple[str, ...]  # where the code may go, e.g. ("Location", "Name")
    expires_at: datetime
    checked_at: datetime | None
    verified_at: datetime | None
    found: bool | None = None  # the outcome of a check just made, if any


def new_code() -> str:
    return "KV-" + "".join(secrets.choice(_ALPHABET) for _ in range(8))


def code_in_profile(platform: str, payload: Mapping[str, Any], code: str) -> bool:
    """Whether `code` is in one of the profile fields users can edit (case-insensitive)."""
    if payload.get("disabled"):  # a closed Lichess account
        return False
    for path, _label in WHERE.get(platform, ()):
        value: Any = payload
        for key in path:
            value = value.get(key) if isinstance(value, Mapping) else None
        if isinstance(value, str) and code.upper() in value.upper():
            return True
    return False


def start_claim(
    session_factory: sessionmaker[Session],
    *,
    user_id: int,
    platform: str,
    username: str,
    now: datetime | None = None,
) -> ClaimView:
    """Begin (or continue) claiming an account: returns the user's open claim on it, with
    a fresh code if the old one expired. The account is saved for the user too."""
    now = now or datetime.now(UTC)
    with session_factory.begin() as session:
        claims, users = ClaimRepository(session), UserRepository(session)
        player = PlayerRepository(session).resolve_from_profile(
            platform=platform, username=username.strip(), platform_player_id=None
        )
        user = users.user(user_id)
        assert user is not None
        users.link(user, player)
        claim = claims.open_claim(user_id, player.id)
        if claim is not None and claim.status == "pending" and claim.expires_at <= now:
            claims.revoke([claim.id])
            claim = None
        if claim is None:
            if claims.pending_count(user_id, now) >= MAX_PENDING:
                raise TooManyClaimsError(
                    f"you have {MAX_PENDING} verifications in progress: finish or remove one"
                )
            claim = claims.add(
                user_id=user_id,
                player_id=player.id,
                code=new_code(),
                expires_at=now + timedelta(hours=CLAIM_HOURS),
            )
            log.info("claim_started", user_id=user_id, player_id=player.id)
        return _view(claim, player)


def check_claim(
    session_factory: sessionmaker[Session],
    *,
    user_id: int,
    claim_id: int,
    fetch_profile: ProfileFetcher,
    now: datetime | None = None,
) -> ClaimView:
    """Look for the claim's code in the account's public profile; verify it if found.
    Raises ClaimNotFoundError, ClaimExpiredError, CheckTooSoonError, or the fetcher's
    PlayerNotFoundError / SourceUnavailableError."""
    now = now or datetime.now(UTC)
    with session_factory.begin() as session:
        claims = ClaimRepository(session)
        claim = claims.get(user_id, claim_id, lock=True)
        if claim is None or claim.status == "revoked":
            raise ClaimNotFoundError(f"verification {claim_id} not found")
        player = session.get_one(Player, claim.player_id)
        if claim.status == "verified":
            return _view(claim, player)
        if claim.expires_at <= now:
            raise ClaimExpiredError("this code has expired: start again for a new one")
        if claim.checked_at is not None and claim.checked_at + CHECK_SPACING > now:
            raise CheckTooSoonError(claim.checked_at + CHECK_SPACING - now)
        claim.checked_at = now  # committed before the request: spacing holds even if it fails
        platform, username, code = player.platform, player.username, claim.code

    payload = fetch_profile(platform, username)  # outside any transaction: network
    found = code_in_profile(platform, payload, code)

    with session_factory.begin() as session:
        claims = ClaimRepository(session)
        claim = claims.get(user_id, claim_id, lock=True)
        if claim is None or claim.status == "revoked":  # removed while we were checking
            raise ClaimNotFoundError(f"verification {claim_id} not found")
        player = session.get_one(Player, claim.player_id)
        if found and claim.status == "pending":
            others = [c.id for c in claims.verified_claims_on(player.id) if c.id != claim.id]
            claims.revoke(others)  # the newest proof of control wins
            session.flush()
            claim.status, claim.verified_at = "verified", now
            log.info("claim_verified", user_id=user_id, player_id=player.id,
                     replaced=len(others))  # fmt: skip
        return _view(claim, player, found=found)


def list_claims(session: Session, user_id: int) -> list[ClaimView]:
    return [_view(c, p) for c, p in ClaimRepository(session).open_claims(user_id)]


def remove_claim(session_factory: sessionmaker[Session], *, user_id: int, claim_id: int) -> None:
    """Withdraw a pending claim or give up a verified one."""
    with session_factory.begin() as session:
        claims = ClaimRepository(session)
        claim = claims.get(user_id, claim_id, lock=True)
        if claim is None or claim.status == "revoked":
            raise ClaimNotFoundError(f"verification {claim_id} not found")
        claims.revoke([claim.id])


def _view(claim: ProfileClaim, player: Player, *, found: bool | None = None) -> ClaimView:
    return ClaimView(
        claim_id=claim.id,
        platform=player.platform,
        username=player.username,
        status=claim.status,
        code=claim.code if claim.status == "pending" else None,
        fields=tuple(label for _path, label in WHERE.get(player.platform, ())),
        expires_at=claim.expires_at,
        checked_at=claim.checked_at,
        verified_at=claim.verified_at,
        found=found,
    )
