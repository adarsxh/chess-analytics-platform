"""user accounts: the app schema with users, sessions and linked players

V4 / Phase 20 (ADR-039): email + password accounts, API sessions (only the token's
SHA-256 is stored) and the chess accounts each user linked.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-16 10:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _now(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.text("now()"),
                     nullable=False)  # fmt: skip


def _id() -> sa.Column:
    return sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False)


def upgrade() -> None:
    op.execute("CREATE SCHEMA app")
    op.create_table(
        "users",
        _id(),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        _now("created_at"),
        _now("updated_at"),
        sa.CheckConstraint("email LIKE '%_@_%'", name=op.f("ck_users_email_has_at")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        schema="app",
    )
    op.create_index("uq_users_lower_email", "users", [sa.text("lower(email)")], unique=True,
                    schema="app")  # fmt: skip
    op.create_table(
        "sessions",
        _id(),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        _now("created_at"),
        sa.ForeignKeyConstraint(["user_id"], ["app.users.id"],
                                name=op.f("fk_sessions_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_sessions_token_hash")),
        schema="app",
    )  # fmt: skip
    op.create_index(op.f("ix_sessions_user_id"), "sessions", ["user_id"], schema="app")
    op.create_table(
        "user_players",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("player_id", sa.BigInteger(), nullable=False),
        _now("added_at"),
        sa.ForeignKeyConstraint(["user_id"], ["app.users.id"],
                                name=op.f("fk_user_players_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["player_id"], ["core.players.id"],
                                name=op.f("fk_user_players_player_id_players"),
                                ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("user_id", "player_id", name=op.f("pk_user_players")),
        schema="app",
    )  # fmt: skip
    op.create_index(op.f("ix_user_players_player_id"), "user_players", ["player_id"],
                    schema="app")  # fmt: skip


def downgrade() -> None:
    op.drop_table("user_players", schema="app")
    op.drop_table("sessions", schema="app")
    op.drop_table("users", schema="app")
    op.execute("DROP SCHEMA app")
