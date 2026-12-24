"""Once-a-day tasks run by the workers (ADR-041): the daily sync of owned accounts (ADR-054).

Every worker calls `run_due_tasks` about once a minute. A task is due once the day's
start hour (UTC) has passed and it has not run that day; whichever worker inserts the
day's `ops.schedule_runs` row first runs it, in the same transaction, so it runs exactly
once a day however many workers there are. A machine that was off at that hour catches
up as soon as a worker starts.
"""

from datetime import UTC, datetime

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.services.sync import enqueue_sync
from chess_analytics.storage.models.app import ProfileClaim
from chess_analytics.storage.models.core import Player
from chess_analytics.storage.models.ops import ScheduleRun
from chess_analytics.storage.repositories.jobs import PRIORITY_BACKGROUND

DAILY_SYNC = "daily_sync"

log = structlog.get_logger(__name__)


def run_daily_sync(
    session_factory: sessionmaker[Session], *, hour_utc: int, now: datetime | None = None
) -> int | None:
    """Queue a background sync of every linked account, once per UTC day after `hour_utc`.
    Returns how many syncs were queued, or None if not due (too early, or already ran)."""
    now = now or datetime.now(UTC)
    if now.hour < hour_utc:
        return None
    with session_factory.begin() as session:
        claimed = session.execute(
            insert(ScheduleRun)
            .values(name=DAILY_SYNC, run_date=now.date(), jobs_queued=0)
            .on_conflict_do_nothing()
            .returning(ScheduleRun.name)
        ).scalar()
        if claimed is None:
            return None  # another worker (or an earlier check) ran it today
        players = session.execute(
            select(Player.platform, Player.username)
            # Accounts someone owns (ADR-054); saved profiles sync when someone asks.
            .join(ProfileClaim, ProfileClaim.player_id == Player.id)
            .where(ProfileClaim.status == "verified")
            .where(Player.source_status == "active")  # not unknown or closed ones (ADR-053)
            .distinct()
            .order_by(Player.platform, Player.username)
        ).all()
        for platform, username in players:
            # Background priority: never ahead of a sync or analysis someone is waiting for.
            enqueue_sync(session, platform=platform, username=username,
                         priority=PRIORITY_BACKGROUND)  # fmt: skip
        run = session.get_one(ScheduleRun, (DAILY_SYNC, now.date()))
        run.jobs_queued = len(players)
    log.info("daily_sync_queued", day=now.date().isoformat(), syncs=len(players))
    return len(players)
