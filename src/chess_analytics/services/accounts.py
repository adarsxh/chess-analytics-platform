"""User accounts: register, sign in and out, link chess accounts (ADR-039).

Passwords are hashed with argon2id (memory-hard: slow to brute-force even on GPUs).
A session is a random 256-bit token handed to the client once; the database keeps only
its SHA-256, so a leaked database copy cannot be used to sign in. Tokens expire after
`session_days`.
"""

import hashlib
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


def login(
    session_factory: sessionmaker[Session], *, email: str, password: str, session_days: int
) -> SignedIn:
    with session_factory.begin() as session:
        users = UserRepository(session)
        user = users.by_email(email.strip())
        try:
            _hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
        except (VerifyMismatchError, InvalidHashError):
            user = None
        if user is None:
            raise InvalidCredentialsError("wrong email or password")  # never say which
        if _hasher.check_needs_rehash(user.password_hash):  # parameters were strengthened
            user.password_hash = _hasher.hash(password)
        users.remove_expired_sessions(user, now=datetime.now(UTC))
        signed_in = _start_session(users, user, session_days)
    log.info("user_signed_in", user_id=signed_in.user_id)
    return signed_in


def logout(session: Session, token: str) -> None:
    UserRepository(session).remove_session(token_hash(token))


def authenticate(session: Session, token: str) -> User | None:
    """The user a session token belongs to, or None if unknown or expired."""
    return UserRepository(session).user_for_token(token_hash(token), now=datetime.now(UTC))


def link_player(session: Session, user: User, *, platform: str, username: str) -> Player:
    """Link a chess account. Unverified (ADR-039); an account never synced yet becomes a
    placeholder player until its first sync."""
    player = PlayerRepository(session).resolve_from_profile(
        platform=platform, username=username.strip(), platform_player_id=None
    )
    UserRepository(session).link(user, player)
    return player


def _start_session(users: UserRepository, user: User, session_days: int) -> SignedIn:
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + timedelta(days=session_days)
    users.add_session(user, token_hash=token_hash(token), expires_at=expires_at)
    return SignedIn(user_id=user.id, email=user.email, token=token, expires_at=expires_at)
