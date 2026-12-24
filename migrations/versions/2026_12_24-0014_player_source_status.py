"""player source status: what the platform said at the last sync

V5 (ADR-053): `not_found` (404) and `closed` (410) accounts are left out of the daily sync.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-24 02:34:58.131816+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "players",
        sa.Column("source_status", sa.Text(), server_default="active", nullable=False),
        schema="core",
    )
    op.add_column(
        "players",
        sa.Column("source_status_at", sa.DateTime(timezone=True), nullable=True),
        schema="core",
    )
    op.create_check_constraint(
        op.f("ck_players_source_status"),
        "players",
        "source_status IN ('active', 'not_found', 'closed')",
        schema="core",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_players_source_status"), "players", schema="core", type_="check")
    op.drop_column("players", "source_status_at", schema="core")
    op.drop_column("players", "source_status", schema="core")
