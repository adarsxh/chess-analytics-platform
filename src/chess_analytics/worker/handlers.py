"""Job handlers: one function per job type, plus how their failures are classified.

A handler receives the job's payload and either returns (success) or raises:
- PermanentJobError: retrying cannot help (unknown player, malformed payload) → failed;
- RetryableJobError: may work later (Chess.com down) → requeued with backoff.
Any other exception is treated as retryable too: attempts are bounded by max_attempts,
and a genuine bug ends up `failed` with its message in `last_error`.
"""

from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from typing import Any, Protocol

import structlog
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.config import Settings
from chess_analytics.engine.base import Engine, EngineError
from chess_analytics.engine.stockfish import StockfishEngine
from chess_analytics.ingestion.base import (
    GameSource,
    PlayerClosedError,
    PlayerNotFoundError,
    SourceUnavailableError,
)
from chess_analytics.ingestion.sources import UnsupportedPlatformError, open_source
from chess_analytics.services.analyse import (
    ANALYSE_JOB_TYPE,
    ANALYSE_PLAYER_JOB_TYPE,
    GameNotFoundError,
    analyse_game,
    queue_all_for_analysis,
    queue_latest_for_analysis,
)
from chess_analytics.services.enrich import ENRICH_JOB_TYPE, enrich_opponents, queue_enrichment
from chess_analytics.services.schedule import run_daily_sync
from chess_analytics.services.sync import (
    SYNC_JOB_TYPE,
    SyncSummary,
    record_source_status,
    sync_player,
)
from chess_analytics.storage.repositories.analysis import AnalysisRepository

log = structlog.get_logger(__name__)

Handler = Callable[[Mapping[str, Any]], None]
SourceFactory = Callable[[str], AbstractContextManager[GameSource]]


class PermanentJobError(Exception):
    """The job can never succeed as requested."""


class RetryableJobError(Exception):
    """The job failed for a reason that may go away (network, rate limit, outage)."""


# ------------------------------------------------------------------ engine ---


class ClosableEngine(Engine, Protocol):
    def close(self) -> None: ...


class EngineHolder:
    """The worker's engine: one process, started on first use and kept for later jobs
    (starting Stockfish and loading its network takes ~0.5 s). After an engine failure
    it is discarded, so the next job starts a fresh process."""

    def __init__(self, factory: Callable[[], ClosableEngine]) -> None:
        self._factory = factory
        self._engine: ClosableEngine | None = None

    def get(self) -> ClosableEngine:
        if self._engine is None:
            self._engine = self._factory()
        return self._engine

    def discard(self) -> None:
        engine, self._engine = self._engine, None
        if engine is not None:
            try:
                engine.close()
            except EngineError:  # it was already broken; nothing more to clean up
                log.warning("engine_close_failed")

    close = discard


# ---------------------------------------------------------------- handlers ---


def handle_sync_player(
    payload: Mapping[str, Any],
    *,
    session_factory: sessionmaker[Session],
    source_factory: SourceFactory,
    on_synced: Callable[[SyncSummary], None] | None = None,
) -> None:
    platform, username = payload.get("platform"), payload.get("username")
    if not platform or not username:
        raise PermanentJobError(f"invalid sync_player payload: {dict(payload)}")

    with source_factory(platform) as source:
        try:
            summary = sync_player(username, source=source, session_factory=session_factory)
        except PlayerNotFoundError as exc:
            closed = isinstance(exc, PlayerClosedError)
            record_source_status(session_factory, platform=platform, username=username,
                                 status="closed" if closed else "not_found")  # fmt: skip
            reason = "account closed" if closed else "player not found"
            raise PermanentJobError(f"{reason}: {username}") from exc

    record_source_status(session_factory, platform=platform, username=username, status="active")
    if summary.status != "succeeded":
        # sync_player already recorded the failure on its ingestion run.
        raise RetryableJobError(summary.error or "sync failed")
    if on_synced is not None:
        on_synced(summary)


def handle_analyse_game(
    payload: Mapping[str, Any], *, session_factory: sessionmaker[Session], engines: EngineHolder
) -> None:
    game_id = payload.get("game_id")
    if type(game_id) is not int or game_id < 1:  # `type is`: True is an int, not a game id
        raise PermanentJobError(f"invalid analyse_game payload: {dict(payload)}")
    try:
        analyse_game(game_id, engine=engines.get(), session_factory=session_factory)
    except GameNotFoundError as exc:
        raise PermanentJobError(str(exc)) from exc
    except EngineError as exc:
        engines.discard()  # the process may be dead: the retry starts a new one
        raise RetryableJobError(f"engine failed: {exc}") from exc


def handle_analyse_player(
    payload: Mapping[str, Any],
    *,
    session_factory: sessionmaker[Session],
    engines: EngineHolder,
    max_games: int | None = None,
) -> None:
    """ "Analyse all": queue a bulk analysis of every game this worker's engine config
    hasn't analysed. Needs the engine only for its identity (version and settings)."""
    platform, username = payload.get("platform"), payload.get("username")
    requested_by = payload.get("requested_by")
    if not platform or not username or not (requested_by is None or type(requested_by) is int):
        raise PermanentJobError(f"invalid analyse_player payload: {dict(payload)}")
    try:
        queued = queue_all_for_analysis(
            platform=platform, username=username, engine=engines.get(),
            session_factory=session_factory, max_games=max_games, requested_by=requested_by,
        )  # fmt: skip
    except EngineError as exc:
        engines.discard()
        raise RetryableJobError(f"engine failed: {exc}") from exc
    if queued is None:
        raise PermanentJobError(f"player not found: {username}")


def handle_enrich_players(
    payload: Mapping[str, Any],
    *,
    session_factory: sessionmaker[Session],
    source_factory: SourceFactory,
) -> None:
    """One batch of opponent profiles (ADR-033); queues the next batch while any remain."""
    platform, username = payload.get("platform"), payload.get("username")
    if not platform or not username:
        raise PermanentJobError(f"invalid enrich_players payload: {dict(payload)}")
    with source_factory(platform) as source:
        try:
            result = enrich_opponents(
                platform=platform, username=username, source=source,
                session_factory=session_factory,
            )  # fmt: skip
        except SourceUnavailableError as exc:
            raise RetryableJobError(f"profiles unavailable: {exc}") from exc
    if result is None:
        raise PermanentJobError(f"player not found: {username}")
    if result.more:
        queue_enrichment(session_factory, platform=platform, username=username,
                         continuation=True)  # fmt: skip


def queue_auto_analysis(
    summary: SyncSummary,
    *,
    latest: int,
    session_factory: sessionmaker[Session],
    engines: EngineHolder,
) -> None:
    """After a sync: queue background analysis of the player's newest games. A broken
    engine doesn't fail the sync (its data is stored); it is logged and skipped."""
    try:
        queue_latest_for_analysis(
            summary.player_id, latest=latest, engine=engines.get(), session_factory=session_factory
        )
    except EngineError:
        engines.discard()
        log.warning("auto_analysis_skipped", player_id=summary.player_id, exc_info=True)


def after_sync(
    summary: SyncSummary,
    *,
    latest: int,
    session_factory: sessionmaker[Session],
    engines: EngineHolder,
) -> None:
    """Background work a successful sync starts: analysis of the newest games, then the
    profiles (countries) of new opponents (ADR-033), queued after them at the same priority."""
    queue_auto_analysis(summary, latest=latest, session_factory=session_factory,
                        engines=engines)  # fmt: skip
    queue_enrichment(session_factory, platform=summary.platform, username=summary.username,
                     continuation=False)  # fmt: skip


def register_engine_config(engines: EngineHolder, session_factory: sessionmaker[Session]) -> None:
    """Record this worker's engine config at startup. It becomes the newest config, so
    "Analyse all" counts progress against it at once, before the first game is analysed
    with it (e.g. right after the settings changed, ADR-034)."""
    try:
        engine = engines.get()
    except EngineError:
        engines.discard()
        log.warning("engine_config_not_registered", exc_info=True)
        return
    with session_factory.begin() as session:
        repo = AnalysisRepository(session)
        config_id = repo.get_or_create_config(engine.identity, engine.settings).id
    log.info("engine_config_registered", config_id=config_id,
             nodes=engine.settings.nodes_per_position, multipv=engine.settings.multipv)  # fmt: skip


def build_handlers(
    settings: Settings, session_factory: sessionmaker[Session], engines: EngineHolder
) -> dict[str, Handler]:
    """Wire real dependencies into the handlers."""

    def source_factory(platform: str) -> AbstractContextManager[GameSource]:
        try:
            return open_source(platform, settings)
        except UnsupportedPlatformError as exc:
            raise PermanentJobError(str(exc)) from exc

    def on_synced(summary: SyncSummary) -> None:
        after_sync(summary, latest=settings.auto_analyse_latest_n,
                   session_factory=session_factory, engines=engines)  # fmt: skip

    return {
        SYNC_JOB_TYPE: lambda payload: handle_sync_player(
            payload,
            session_factory=session_factory,
            source_factory=source_factory,
            on_synced=on_synced,
        ),
        ANALYSE_JOB_TYPE: lambda payload: handle_analyse_game(
            payload, session_factory=session_factory, engines=engines
        ),
        ANALYSE_PLAYER_JOB_TYPE: lambda payload: handle_analyse_player(
            payload,
            session_factory=session_factory,
            engines=engines,
            max_games=settings.analyse_all_max_games,
        ),
        ENRICH_JOB_TYPE: lambda payload: handle_enrich_players(
            payload, session_factory=session_factory, source_factory=source_factory
        ),
    }


def stockfish_holder(settings: Settings) -> EngineHolder:
    return EngineHolder(lambda: StockfishEngine.from_settings(settings))


def daily_tasks(
    settings: Settings, session_factory: sessionmaker[Session]
) -> Callable[[], None] | None:
    """The clock-driven work this worker checks for between jobs (ADR-041)."""
    if not settings.daily_sync_enabled:
        return None

    def check() -> None:
        run_daily_sync(session_factory, hour_utc=settings.daily_sync_hour_utc)

    return check
