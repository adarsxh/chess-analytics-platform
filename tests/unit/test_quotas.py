"""Per-user limits (ADR-052): when a user is over, and when they may start again."""

from datetime import UTC, datetime, timedelta

import pytest

from chess_analytics.services.quotas import Quota, QuotaExceededError, enforce

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)
QUOTA = Quota(user_id=1, job_type="sync_player", per_day=2, what="syncs")


class FakeJobs:
    def __init__(self, *hours_ago: float) -> None:
        self.times = sorted(NOW - timedelta(hours=h) for h in hours_ago)

    def requested_since(self, user_id, job_type, since, *, priority=None):
        return [t for t in self.times if t > since]


def test_within_the_limit_passes() -> None:
    enforce(FakeJobs(5, 0), QUOTA, now=NOW)  # type: ignore[arg-type]


def test_over_the_limit_says_when_to_retry() -> None:
    # Earlier jobs 20 h and 10 h ago, the new one now: allowed again when the 20 h one
    # leaves the 24 h window, in 4 hours.
    with pytest.raises(QuotaExceededError) as raised:
        enforce(FakeJobs(20, 10, 0), QUOTA, now=NOW)  # type: ignore[arg-type]
    assert raised.value.retry_after == timedelta(hours=4)
    assert raised.value.retry_after_seconds == 4 * 3600 + 1
    assert str(raised.value) == ("daily limit reached: 2 syncs per 24 hours; try again in 4 hours")


def test_jobs_older_than_a_day_do_not_count() -> None:
    enforce(FakeJobs(30, 25, 10, 0), QUOTA, now=NOW)  # type: ignore[arg-type]


def test_a_short_wait_is_in_minutes() -> None:
    with pytest.raises(QuotaExceededError, match="try again in 30 minutes"):
        enforce(FakeJobs(23.5, 1, 0), QUOTA, now=NOW)  # type: ignore[arg-type]
