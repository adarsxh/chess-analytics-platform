"""login failures: a limit on wrong passwords per email

V5 (ADR-049): failed sign-ins in the last window block an email after too many; rows
older than the window are deleted as new ones come in.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-23 11:19:54.940789+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "login_failures",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("email_key", sa.Text(), nullable=False),
        sa.Column("failed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_login_failures")),
        schema="app",
    )
    op.create_index(
        op.f("ix_login_failures_email_key_failed_at"),
        "login_failures",
        ["email_key", "failed_at"],
        unique=False,
        schema="app",
    )
    op.create_index(
        op.f("ix_login_failures_failed_at"),
        "login_failures",
        ["failed_at"],
        unique=False,
        schema="app",
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_login_failures_failed_at"), table_name="login_failures", schema="app")
    op.drop_index(
        op.f("ix_login_failures_email_key_failed_at"), table_name="login_failures", schema="app"
    )
    op.drop_table("login_failures", schema="app")
