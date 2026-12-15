"""allow the "lichess" platform and the "classical" time class

V3 / Phase 18 (ADR-038): Lichess games and players sit next to Chess.com's in the same
tables. Lichess has a classical time class that Chess.com folds into rapid. Written by
hand: autogenerate does not detect CHECK constraint changes.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-15 10:00:00.000000+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copies: a migration must not change when the model's constants change later.
OLD_PLATFORMS = ("chesscom",)
NEW_PLATFORMS = ("chesscom", "lichess")
OLD_TIME_CLASSES = ("bullet", "blitz", "rapid", "daily")
NEW_TIME_CLASSES = ("bullet", "blitz", "rapid", "classical", "daily")

PLATFORM_TABLES = (("raw", "raw_games"), ("core", "players"), ("core", "games"))


def _check(schema: str, table: str, column: str, allowed: tuple[str, ...]) -> None:
    name = op.f(f"ck_{table}_{column}")
    op.drop_constraint(name, table, schema=schema, type_="check")
    listed = ", ".join(f"'{value}'" for value in allowed)
    op.create_check_constraint(name, table, f"{column} IN ({listed})", schema=schema)


def upgrade() -> None:
    for schema, table in PLATFORM_TABLES:
        _check(schema, table, "platform", NEW_PLATFORMS)
    _check("core", "games", "time_class", NEW_TIME_CLASSES)


def downgrade() -> None:
    # Fails loudly if Lichess rows exist: delete them first (raw is the source of truth,
    # so a re-sync after upgrading again restores them).
    _check("core", "games", "time_class", OLD_TIME_CLASSES)
    for schema, table in PLATFORM_TABLES:
        _check(schema, table, "platform", OLD_PLATFORMS)
