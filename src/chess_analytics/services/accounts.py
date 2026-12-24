"""User accounts: register, sign in and out, link chess accounts (ADR-039).

Passwords are hashed with argon2id (memory-hard: slow to brute-force even on GPUs).
A session is a random 256-bit token handed to the client once; the database keeps only
its SHA-256, so a leaked database copy cannot be used to sign in. Tokens expire after
`session_days`.
"""

import hashlib
import math
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import structlog
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.storage.models.app import User
from chess_analytics.storage.models.core import Player
from chess_analytics.storage.repositories.players import PlayerRepository
from chess_analytics.storage.repositories.users import UserRepository

MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 128  # argon2 handles more, but there's no need to accept megabytes

log = structlog.get_logger(__name__)
_hasher = PasswordHasher()  # argon2id with the library's current recommended parameters
# Verified when the email is unknown, so "no such user" takes as long as "wrong password"
# and response times don't reveal which addresses have accounts.
_DUMMY_HASH = _hasher.hash("not a real password")


class AccountError(Exception):
    """A request that can't succeed as made; the message is safe to show the user."""


class EmailTakenError(AccountError):
    pass


class InvalidCredentialsError(AccountError):
    pass


class TooManyFailuresError(AccountError):
    """Too many wrong passwords for this email lately (ADR-049)."""

    def __init__(self, retry_after: timedelta) -> None:
        self.retry_after_seconds = max(1, math.ceil(retry_after.total_seconds()))
        minutes = math.ceil(self.retry_after_seconds / 60)
        super().__init__(
            f"too many failed sign-ins for this email: try again in {minutes} "
            f"minute{'' if minutes == 1 else 's'}"
        )


@dataclass(frozen=True, slots=True)
class SignedIn:
    user_id: int
    email: str
    token: str  # give to the client once; never stored or logged
    expires_at: datetime


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def validate_password(password: str) -> None:
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise AccountError(
            f"password must be {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters"
        )


def register(
    session_factory: sessionmaker[Session], *, email: str, password: str, session_days: int
) -> SignedIn:
    validate_password(password)
    email = email.strip()
    password_hash = _hasher.hash(password)
    try:
        with session_factory.begin() as session:
            users = UserRepository(session)
            user = users.add(email=email, password_hash=password_hash)
            signed_in = _start_session(users, user, session_days)
    except IntegrityError as exc:
        raise EmailTakenError("an account with this email already exists") from exc
    log.info("user_registered", user_id=signed_in.user_id)
    return signed_in


@dataclass(frozen=True, slots=True)
class LoginLimit:
    """ADR-049: `max_failures` wrong passwords for one email within `window` block it."""

    max_failures: int = 5
    window: timedelta = timedelta(minutes=15)


def login(
    session_factory: sessionmaker[Session],
    *,
    email: str,
    password: str,
    session_days: int,
    limit: LoginLimit = LoginLimit(),  # noqa: B008 - frozen, safe as a default
    now: datetime | None = None,
) -> SignedIn:
    now = now or datetime.now(UTC)
    email_key = email.strip().lower()
    blocked_for: timedelta | None = None
    signed_in: SignedIn | None = None
    # One transaction whatever happens, so a failure is recorded even though we then refuse.
    with session_factory.begin() as session:
        users = UserRepository(session)
        users.lock_email(email_key)
        failures = users.failures_since(email_key, now - limit.window)
        if len(failures) >= limit.max_failures:
            # Blocked: no password check (no work for the attacker's guesses, none counted).
            # Open again once enough failures have left the window.
            blocked_for = failures[-limit.max_failures] + limit.window - now
        else:
            user = users.by_email(email_key)
            try:
                _hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
            except (VerifyMismatchError, InvalidHashError):
                user = None
            if user is None:
                users.remove_failures_before(now - limit.window)
                users.add_failure(email_key, now)
            else:
                users.clear_failures(email_key)
                if _hasher.check_needs_rehash(user.password_hash):  # parameters strengthened
                    user.password_hash = _hasher.hash(password)
                users.remove_expired_sessions(user, now=now)
                signed_in = _start_session(users, user, session_days)
    if blocked_for is not None:
        log.warning("sign_in_blocked", failures=len(failures))  # no email in logs
        raise TooManyFailuresError(blocked_for)
    if signed_in is None:
        raise InvalidCredentialsError("wrong email or password")  # never say which
    log.info("user_signed_in", user_id=signed_in.user_id)
    return signed_in


@dataclass(frozen=True, slots=True)
class ResetLink:
    email: str  # the account's address, as stored
    token: str  # goes in the link only; never stored or logged


def request_password_reset(
    session_factory: sessionmaker[Session],
    *,
    email: str,
    minutes: int,
    max_per_hour: int,
    now: datetime | None = None,
) -> ResetLink | None:
    """A one-time reset token for the account with this email (ADR-051), or None: no such
    account, or `max_per_hour` links already asked for. The caller answers the same either
    way, so the answer never reveals whether an email has an account."""
    now = now or datetime.now(UTC)
    with session_factory.begin() as session:
        users = UserRepository(session)
        user = users.by_email(email.strip())
        if user is None:
            return None
        if users.resets_since(user, now - timedelta(hours=1)) >= max_per_hour:
            log.warning("password_reset_limited", user_id=user.id)
            return None
        token = secrets.token_urlsafe(32)
        users.add_reset(
            user, token_hash=token_hash(token), expires_at=now + timedelta(minutes=minutes)
        )
        link, user_id = ResetLink(email=user.email, token=token), user.id
    log.info("password_reset_requested", user_id=user_id)
    return link


class InvalidResetError(AccountError):
    pass


def reset_password(
    session_factory: sessionmaker[Session],
    *,
    token: str,
    password: str,
    now: datetime | None = None,
) -> None:
    """Set a new password with a reset token: once, before it expires. Signs the user out
    everywhere (a stolen session ends too) and lifts the sign-in limit for their email."""
    validate_password(password)
    now = now or datetime.now(UTC)
    with session_factory.begin() as session:
        users = UserRepository(session)
        reset = users.reset_for_token(token_hash(token))
        user = users.user(reset.user_id) if reset else None
        if reset is None or user is None or reset.used_at is not None or reset.expires_at <= now:
            raise InvalidResetError("this reset link is invalid or has expired: ask for a new one")
        reset.used_at = now
        user.password_hash = _hasher.hash(password)
        users.remove_all_sessions(user)
        users.clear_failures(user.email.strip().lower())
        user_id = user.id
    log.info("password_reset", user_id=user_id)


def logout(session: Session, token: str) -> None:
    UserRepository(session).remove_session(token_hash(token))


def authenticate(session: Session, token: str) -> User | None:
    """The user a session token belongs to, or None if unknown or expired."""
    return UserRepository(session).user_for_token(token_hash(token), now=datetime.now(UTC))


class TooManyPlayersError(AccountError):
    pass


def link_player(
    session: Session, user: User, *, platform: str, username: str, max_players: int | None = None
) -> Player:
    """Link a chess account. Unverified (ADR-039); an account never synced yet becomes a
    placeholder player until its first sync. With `max_players`, a user who already has
    that many linked can't add another (linking one already linked is fine)."""
    users = UserRepository(session)
    player = PlayerRepository(session).resolve_from_profile(
        platform=platform, username=username.strip(), platform_player_id=None
    )
    linked = users.linked_players(user)
    if (
        max_players is not None
        and len(linked) >= max_players
        and all(p.id != player.id for p in linked)
    ):
        raise TooManyPlayersError(
            f"you can link at most {max_players} accounts: remove one to add another"
        )
    users.link(user, player)
    return player


def _start_session(users: UserRepository, user: User, session_days: int) -> SignedIn:
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + timedelta(days=session_days)
    users.add_session(user, token_hash=token_hash(token), expires_at=expires_at)
    return SignedIn(user_id=user.id, email=user.email, token=token, expires_at=expires_at)
