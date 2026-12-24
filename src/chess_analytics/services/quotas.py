"""Per-user limits on the work users can start (ADR-052).

Syncs and engine analyses cost CPU and calls to Chess.com / Lichess, so each user may
start a limited number per rolling 24 hours. Only jobs that were actually created count:
asking again for work already queued returns that job and costs nothing.

A limit is checked *after* the job is inserted, in the same transaction: if the user is
now over it, raising rolls the insert back. That way a request that only joins an
existing job is never refused.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from chess_analytics.storage.repositories.jobs import JobRepository

WINDOW = timedelta(hours=24)


@dataclass(frozen=True, slots=True)
class Quota:
    """At most `per_day` jobs of `job_type` (at `priority`, if given) per user per WINDOW."""

    user_id: int
    job_type: str
    per_day: int
    what: str  # for the message, e.g. "syncs"
    priority: int | None = None


class QuotaExceededError(Exception):
    def __init__(self, quota: Quota, retry_after: timedelta) -> None:
        self.retry_after = retry_after
        super().__init__(
            f"daily limit reached: {quota.per_day} {quota.what} per 24 hours; "
            f"try again in {_duration(retry_after)}"
        )

    @property
    def retry_after_seconds(self) -> int:
        return max(1, int(self.retry_after.total_seconds()) + 1)


def enforce(jobs: JobRepository, quota: Quota, *, now: datetime | None = None) -> None:
    """Raise QuotaExceededError if the user's jobs in the window (the one just created
    included) are more than allowed. Call inside the transaction that created it."""
    now = now or datetime.now(UTC)
    times = jobs.requested_since(
        quota.user_id, quota.job_type, now - WINDOW, priority=quota.priority
    )
    if len(times) <= quota.per_day:
        return
    earlier = times[:-1]  # without the job just created (the newest)
    # Allowed again once enough earlier jobs leave the window: when earlier[-per_day] does.
    raise QuotaExceededError(quota, max(earlier[-quota.per_day] + WINDOW - now, timedelta(0)))


def _duration(delta: timedelta) -> str:
    minutes = max(1, -(-int(delta.total_seconds()) // 60))
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    hours = -(-minutes // 60)
    return f"{hours} hour{'s' if hours != 1 else ''}"
