"""schedule runs: once-a-day tasks such as the daily sync

V4 / Phase 23 (ADR-041): workers check the clock; the (name, run_date) primary key lets
exactly one of them run a task per day.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-16 18:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "schedule_runs",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("run_date", sa.Date(), nullable=False),
        sa.Column("ran_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
                  nullable=False),
        sa.Column("jobs_queued", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("name", "run_date", name=op.f("pk_schedule_runs")),
        schema="ops",
    )  # fmt: skip


def downgrade() -> None:
    op.drop_table("schedule_runs", schema="ops")
