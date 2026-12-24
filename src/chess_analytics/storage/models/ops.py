"""`ops` schema: the Postgres-backed job queue (ADR-003, ADR-018, DATA_MODEL.md §4.4).

Deliberately generic: domain tables never reference jobs, so this queue could later be
replaced (Celery, a cloud queue) without breaking lineage.
"""

from datetime import date, datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, SmallInteger, func, text
from sqlalchemy.orm import Mapped, mapped_column

from chess_analytics.storage.schema import OPS, Base, IdMixin, TimestampsMixin, one_of

JOB_TYPES = ("sync_player", "analyse_game", "analyse_player", "enrich_players")
# Jobs that call a platform's API (ADR-053). Chess.com allows unlimited requests made one at
# a time but may refuse parallel ones, and Lichess asks for one at a time: so at most one
# of these runs per platform (payload "platform"), however many workers there are.
SOURCE_JOB_TYPES = ("sync_player", "enrich_players")
# cancelled: a queued job someone withdrew before it ran (e.g. "Stop" on a bulk analysis).
JOB_STATUSES = ("queued", "running", "succeeded", "failed", "cancelled")
ACTIVE_JOB_STATUSES = ("queued", "running")
# The dedup index's predicate, as literal SQL. ON CONFLICT must repeat it, and with bind
# parameters instead of literals Postgres can't match it to the index once the statement
# is prepared (psycopg prepares after 5 runs), so both use this exact text.
ACTIVE_JOB_PREDICATE = "status IN ('queued', 'running')"


class Job(IdMixin, TimestampsMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        one_of("job_type", JOB_TYPES),
        one_of("status", JOB_STATUSES),
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        CheckConstraint("max_attempts >= 1", name="max_attempts_positive"),
        # A running job always holds a lease; otherwise a crashed worker's job could
        # never be detected as abandoned.
        CheckConstraint(
            "status <> 'running' OR locked_until IS NOT NULL", name="running_has_lease"
        ),
        # Deduplication: at most one ACTIVE job per key (finished jobs don't block a new one).
        Index(
            "uq_jobs_dedup_key_active",
            "dedup_key",
            unique=True,
            postgresql_where=text(ACTIVE_JOB_PREDICATE),
        ),
        # Claiming: "next queued job by priority, whose run_after has passed".
        Index(
            "ix_jobs_claimable",
            "priority",
            "run_after",
            postgresql_where=text("status = 'queued'"),
        ),
        # Recovery: "running jobs whose lease has expired".
        Index("ix_jobs_running_lease", "locked_until", postgresql_where=text("status = 'running'")),
        # Per-user limits (ADR-052): "jobs this user started in the last 24 hours".
        Index(None, "requested_by_user_id", "job_type", "created_at"),
        {"schema": OPS},
    )

    job_type: Mapped[str]
    payload: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    status: Mapped[str] = mapped_column(server_default="queued")
    priority: Mapped[int] = mapped_column(SmallInteger, server_default="100")  # lower runs first
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    max_attempts: Mapped[int] = mapped_column(SmallInteger, server_default="3")
    run_after: Mapped[datetime] = mapped_column(server_default=func.now())  # retry backoff
    locked_by: Mapped[str | None]  # worker identity holding the lease
    locked_until: Mapped[datetime | None]  # lease expiry; extended by heartbeats
    dedup_key: Mapped[str | None]  # e.g. "sync:chesscom:someone", "analyse:1001"
    last_error: Mapped[str | None]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    # Who asked for it (ADR-052): only they may see or cancel it, and it counts toward their
    # limits. NULL for the system's own work (daily sync, auto-analysis, enrichment).
    requested_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("app.users.id", ondelete="SET NULL")
    )


class ScheduleRun(Base):
    """One row per scheduled task and day it ran (ADR-041). The primary key makes "once a
    day" hold however many workers check the clock at the same moment."""

    __tablename__ = "schedule_runs"
    __table_args__ = ({"schema": OPS},)

    name: Mapped[str] = mapped_column(primary_key=True)  # e.g. "daily_sync"
    run_date: Mapped[date] = mapped_column(primary_key=True)  # UTC
    ran_at: Mapped[datetime] = mapped_column(server_default=func.now())
    jobs_queued: Mapped[int]
