"""job requesters: who started each job

V5 (ADR-052): only the requester may see or cancel a job, and it counts toward their
daily limits. Existing jobs keep NULL (the system's own work).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-24 02:26:43.517210+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "jobs", sa.Column("requested_by_user_id", sa.BigInteger(), nullable=True), schema="ops"
    )
    op.create_index(
        op.f("ix_jobs_requested_by_user_id_job_type_created_at"),
        "jobs",
        ["requested_by_user_id", "job_type", "created_at"],
        unique=False,
        schema="ops",
    )
    op.create_foreign_key(
        op.f("fk_jobs_requested_by_user_id_users"),
        "jobs",
        "users",
        ["requested_by_user_id"],
        ["id"],
        source_schema="ops",
        referent_schema="app",
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_jobs_requested_by_user_id_users"), "jobs", schema="ops", type_="foreignkey"
    )
    op.drop_index(
        op.f("ix_jobs_requested_by_user_id_job_type_created_at"), table_name="jobs", schema="ops"
    )
    op.drop_column("jobs", "requested_by_user_id", schema="ops")
