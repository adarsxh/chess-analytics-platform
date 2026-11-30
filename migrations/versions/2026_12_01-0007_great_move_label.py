"""allow the "great" move label

Phase 14 (ADR-034): classifier v2 labels a best move "great" when every other move would
have been a mistake or worse (needs the engine's second-best line, MultiPV 2). Written by
hand: autogenerate does not detect CHECK constraint changes.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-01 10:00:00.000000+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copies: a migration must not change when the model's constants change later.
OLD = ("forced", "best", "excellent", "good", "inaccuracy", "mistake", "blunder")
NEW = ("forced", "great", "best", "excellent", "good", "inaccuracy", "mistake", "blunder")


def _labels(allowed: tuple[str, ...]) -> None:
    name = op.f("ck_move_classifications_label")
    op.drop_constraint(name, "move_classifications", schema="analysis", type_="check")
    listed = ", ".join(f"'{label}'" for label in allowed)
    op.create_check_constraint(name, "move_classifications", f"label IN ({listed})",
                               schema="analysis")  # fmt: skip


def upgrade() -> None:
    _labels(NEW)


def downgrade() -> None:
    # Classifier v2 rows may hold "great": remove that version's rows (v1 rows remain, and
    # a v2 classifier would recreate them from the stored evaluations).
    op.execute("DELETE FROM analysis.move_classifications WHERE classifier_version >= 2")
    _labels(OLD)
