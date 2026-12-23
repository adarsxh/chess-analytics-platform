"""Users, their sessions and their linked players (app schema, ADR-039).

Like every repository: no commits here, the caller owns the transaction.
"""

from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from chess_analytics.storage.models.app import (
    LoginFailure,
    PasswordReset,
    User,
    UserPlayer,
    UserSession,
)
from chess_analytics.storage.models.core import Player


class UserRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # ------------------------------------------------------------------ users ---

    def by_email(self, email: str) -> User | None:
        return self._session.scalar(select(User).where(func.lower(User.email) == email.lower()))

    def add(self, *, email: str, password_hash: str) -> User:
        user = User(email=email, password_hash=password_hash)
        self._session.add(user)
        self._session.flush()  # raises IntegrityError if the email is taken
        return user

    # --------------------------------------------------------------- sessions ---

    def add_session(self, user: User, *, token_hash: str, expires_at: datetime) -> None:
        row = UserSession(user_id=user.id, token_hash=token_hash, expires_at=expires_at)
        self._session.add(row)

    def user_for_token(self, token_hash: str, *, now: datetime) -> User | None:
        return self._session.scalar(
            select(User)
            .join(UserSession, UserSession.user_id == User.id)
            .where(UserSession.token_hash == token_hash, UserSession.expires_at > now)
        )

    def remove_session(self, token_hash: str) -> None:
        self._session.execute(delete(UserSession).where(UserSession.token_hash == token_hash))

    def remove_expired_sessions(self, user: User, *, now: datetime) -> None:
        self._session.execute(
            delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= now)
        )

    def remove_all_sessions(self, user: User) -> None:
        """Sign the user out everywhere (after a password reset)."""
        self._session.execute(delete(UserSession).where(UserSession.user_id == user.id))

    # -------------------------------------------------------- password resets ---

    def add_reset(self, user: User, *, token_hash: str, expires_at: datetime) -> None:
        self._session.add(
            PasswordReset(user_id=user.id, token_hash=token_hash, expires_at=expires_at)
        )

    def resets_since(self, user: User, since: datetime) -> int:
        return (
            self._session.scalar(
                select(func.count())
                .select_from(PasswordReset)
                .where(PasswordReset.user_id == user.id, PasswordReset.created_at > since)
            )
            or 0
        )

    def reset_for_token(self, token_hash: str) -> PasswordReset | None:
        """The reset with this token, locked until the transaction ends (used once)."""
        return self._session.scalar(
            select(PasswordReset).where(PasswordReset.token_hash == token_hash).with_for_update()
        )

    def user(self, user_id: int) -> User | None:
        return self._session.get(User, user_id)

    # ---------------------------------------------------- failed sign-ins ---

    def lock_email(self, email_key: str) -> None:
        """Serialise sign-ins for one email until the transaction ends, so parallel
        attempts can't slip past the limit together."""
        self._session.execute(
            select(func.pg_advisory_xact_lock(func.hashtextextended("login:" + email_key, 0)))
        )

    def failures_since(self, email_key: str, since: datetime) -> list[datetime]:
        """When this email's sign-ins failed since `since`, oldest first."""
        return list(
            self._session.scalars(
                select(LoginFailure.failed_at)
                .where(LoginFailure.email_key == email_key, LoginFailure.failed_at > since)
                .order_by(LoginFailure.failed_at)
            )
        )

    def add_failure(self, email_key: str, at: datetime) -> None:
        self._session.add(LoginFailure(email_key=email_key, failed_at=at))

    def clear_failures(self, email_key: str) -> None:
        self._session.execute(delete(LoginFailure).where(LoginFailure.email_key == email_key))

    def remove_failures_before(self, before: datetime) -> None:
        """Forget failures that no longer count, for every email."""
        self._session.execute(delete(LoginFailure).where(LoginFailure.failed_at <= before))

    # ---------------------------------------------------------------- players ---

    def link(self, user: User, player: Player) -> None:
        self._session.execute(
            insert(UserPlayer).values(user_id=user.id, player_id=player.id).on_conflict_do_nothing()
        )

    def unlink(self, user: User, player: Player) -> bool:
        result = self._session.execute(
            delete(UserPlayer).where(
                UserPlayer.user_id == user.id, UserPlayer.player_id == player.id
            )
        )
        return result.rowcount > 0  # type: ignore[attr-defined]

    def linked_players(self, user: User) -> list[Player]:
        return list(
            self._session.scalars(
                select(Player)
                .join(UserPlayer, UserPlayer.player_id == Player.id)
                .where(UserPlayer.user_id == user.id)
                .order_by(Player.platform, func.lower(Player.username))
            )
        )
