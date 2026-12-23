"""`app` schema: application accounts (V4, ADR-039).

A user is a person using the platform; a player (core.players) is a chess identity on a
platform. A user links any number of players (their Chess.com and Lichess accounts).
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column

from chess_analytics.storage.schema import APP, Base, CreatedAtMixin, IdMixin, TimestampsMixin


class User(IdMixin, TimestampsMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        # One account per address, whatever the case ("Me@x.com" = "me@x.com").
        Index("uq_users_lower_email", text("lower(email)"), unique=True),
        CheckConstraint("email LIKE '%_@_%'", name="email_has_at"),
        {"schema": APP},
    )

    email: Mapped[str]  # as typed; compared case-insensitively
    password_hash: Mapped[str]  # argon2id, with its own salt and parameters (PHC string)


class UserSession(IdMixin, CreatedAtMixin, Base):
    """A signed-in session. The client holds a random token; only its SHA-256 is stored,
    so a copy of the database cannot be used to sign in."""

    __tablename__ = "sessions"
    __table_args__ = (Index(None, "user_id"), {"schema": APP})

    user_id: Mapped[int] = mapped_column(ForeignKey("app.users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(unique=True)
    expires_at: Mapped[datetime]


class UserPlayer(Base):
    """A chess account the user linked (not verified, ADR-039: games are public data)."""

    __tablename__ = "user_players"
    __table_args__ = (Index(None, "player_id"), {"schema": APP})

    user_id: Mapped[int] = mapped_column(
        ForeignKey("app.users.id", ondelete="CASCADE"), primary_key=True
    )
    player_id: Mapped[int] = mapped_column(
        ForeignKey("core.players.id", ondelete="RESTRICT"), primary_key=True
    )
    added_at: Mapped[datetime] = mapped_column(server_default=func.now())


class LoginFailure(IdMixin, Base):
    """A failed sign-in (ADR-049): too many for one email in a short window block it for a
    while. Kept only for that window; a successful sign-in clears its email's rows."""

    __tablename__ = "login_failures"
    __table_args__ = (
        Index(None, "email_key", "failed_at"),
        Index(None, "failed_at"),
        {"schema": APP},
    )

    email_key: Mapped[str]  # lower-cased and trimmed, whether or not an account has it
    failed_at: Mapped[datetime]


class PasswordReset(IdMixin, CreatedAtMixin, Base):
    """A password reset link (ADR-051). Like sessions, only the token's SHA-256 is stored;
    it expires after `password_reset_minutes` and works once (`used_at`)."""

    __tablename__ = "password_resets"
    __table_args__ = (Index(None, "user_id", "created_at"), {"schema": APP})

    user_id: Mapped[int] = mapped_column(ForeignKey("app.users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
