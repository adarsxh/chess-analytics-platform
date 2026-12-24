"""The daily sync of linked accounts (ADR-041): when it's due, and only once a day."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.services.accounts import link_player
from chess_analytics.services.schedule import run_daily_sync
from chess_analytics.services.sync import record_source_status, request_sync
from chess_analytics.storage.models.app import User
from chess_analytics.storage.models.ops import Job, ScheduleRun
from chess_analytics.storage.repositories.jobs import PRIORITY_BACKGROUND
from chess_analytics.storage.repositories.users import UserRepository

from .ownership import verified_claim

pytestmark = pytest.mark.integration

MORNING = datetime(2026, 12, 17, 6, 30, tzinfo=UTC)


def linked_user(
    session_factory, email: str, *accounts: tuple[str, str], verified: bool = True
) -> None:
    """A user who saved these accounts (and owns them, unless `verified=False`)."""
    with session_factory.begin() as session:
        user = UserRepository(session).add(email=email, password_hash="x")
        for platform, username in accounts:
            link_player(session, user, platform=platform, username=username)
        user_id = user.id
    if verified:
        for platform, username in accounts:
            verified_claim(session_factory, user_id, platform, username)


def syncs(session_factory: sessionmaker[Session]) -> list[tuple[str, str, int]]:
    with session_factory() as session:
        jobs = session.scalars(select(Job).where(Job.job_type == "sync_player").order_by(Job.id))
        return [(j.payload["platform"], j.payload["username"], j.priority) for j in jobs]


def test_every_linked_account_is_synced_in_the_background(session_factory) -> None:
    linked_user(session_factory, "a@example.test", ("chesscom", "Alpha"), ("lichess", "alpha"))
    # Saved by a second user too (only one can own it): still synced once.
    linked_user(session_factory, "b@example.test", ("chesscom", "Alpha"), verified=False)

    assert run_daily_sync(session_factory, hour_utc=6, now=MORNING) == 2

    assert syncs(session_factory) == [
        ("chesscom", "Alpha", PRIORITY_BACKGROUND), ("lichess", "alpha", PRIORITY_BACKGROUND),
    ]  # fmt: skip
    with session_factory() as session:
        run = session.scalar(select(ScheduleRun))
        assert (run.name, run.run_date, run.jobs_queued) == ("daily_sync", MORNING.date(), 2)


def test_not_before_the_hour(session_factory) -> None:
    linked_user(session_factory, "a@example.test", ("chesscom", "Alpha"))
    assert run_daily_sync(session_factory, hour_utc=6, now=MORNING.replace(hour=5)) is None
    assert syncs(session_factory) == []


def test_only_once_a_day_then_again_tomorrow(session_factory) -> None:
    linked_user(session_factory, "a@example.test", ("chesscom", "Alpha"))
    assert run_daily_sync(session_factory, hour_utc=6, now=MORNING) == 1
    later = MORNING.replace(hour=23)
    assert run_daily_sync(session_factory, hour_utc=6, now=later) is None  # e.g. another worker
    assert len(syncs(session_factory)) == 1

    tomorrow = MORNING.replace(day=18)
    assert run_daily_sync(session_factory, hour_utc=6, now=tomorrow) == 1


def test_a_sync_already_queued_is_not_doubled(session_factory) -> None:
    linked_user(session_factory, "a@example.test", ("chesscom", "Alpha"))
    request_sync(session_factory, platform="chesscom", username="alpha")  # user clicked Sync
    run_daily_sync(session_factory, hour_utc=6, now=MORNING)
    assert len(syncs(session_factory)) == 1


def test_no_linked_accounts_still_counts_as_run(session_factory) -> None:
    with session_factory.begin() as session:
        session.add(User(email="lonely@example.test", password_hash="x"))
    assert run_daily_sync(session_factory, hour_utc=6, now=MORNING) == 0
    assert run_daily_sync(session_factory, hour_utc=6, now=MORNING) is None


def test_unknown_and_closed_accounts_are_skipped(session_factory) -> None:
    linked_user(session_factory, "a@example.test",
                ("chesscom", "Alive"), ("chesscom", "Ghost"), ("chesscom", "Closed"))  # fmt: skip
    record_source_status(session_factory, platform="chesscom", username="ghost", status="not_found")
    record_source_status(session_factory, platform="chesscom", username="closed", status="closed")

    assert run_daily_sync(session_factory, hour_utc=6, now=MORNING) == 1
    assert syncs(session_factory) == [("chesscom", "Alive", PRIORITY_BACKGROUND)]


def test_saved_profiles_are_not_synced_daily(session_factory) -> None:
    """ADR-054: only accounts someone owns; a saved friend's profile syncs when asked."""
    linked_user(session_factory, "a@example.test", ("chesscom", "Mine"))
    linked_user(session_factory, "b@example.test", ("chesscom", "Friend"), verified=False)
    assert run_daily_sync(session_factory, hour_utc=6, now=MORNING) == 1
    assert syncs(session_factory) == [("chesscom", "Mine", PRIORITY_BACKGROUND)]
