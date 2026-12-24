"""profile claims: proving you own a chess account

V5 (ADR-054): saved accounts (app.user_players) stay as they are, none verified; an owner
verifies with a one-time code in the account's public profile.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-24 06:05:08.883867+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | Sequence[str] | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "profile_claims",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("player_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'verified', 'revoked')", name=op.f("ck_profile_claims_status")
        ),
        sa.ForeignKeyConstraint(
            ["player_id"],
            ["core.players.id"],
            name=op.f("fk_profile_claims_player_id_players"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app.users.id"],
            name=op.f("fk_profile_claims_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_profile_claims")),
        schema="app",
    )
    op.create_index(
        "uq_profile_claims_open_user_player",
        "profile_claims",
        ["user_id", "player_id"],
        unique=True,
        schema="app",
        postgresql_where=sa.text("status IN ('pending', 'verified')"),
    )
    op.create_index(
        "uq_profile_claims_verified_player",
        "profile_claims",
        ["player_id"],
        unique=True,
        schema="app",
        postgresql_where=sa.text("status = 'verified'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_profile_claims_verified_player",
        table_name="profile_claims",
        schema="app",
        postgresql_where=sa.text("status = 'verified'"),
    )
    op.drop_index(
        "uq_profile_claims_open_user_player",
        table_name="profile_claims",
        schema="app",
        postgresql_where=sa.text("status IN ('pending', 'verified')"),
    )
    op.drop_table("profile_claims", schema="app")
