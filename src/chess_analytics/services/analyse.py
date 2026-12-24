"""Analyse a game with the engine and classify its moves (DATA_MODEL.md §6, steps 5–6).

    ┌ tx 1: load game + moves, find/create the config, decide what is needed ┐
    │   fresh analysis + labels for this classifier → nothing to do          │
    │   fresh analysis, labels missing → re-classify stored evals (no engine)│
    │   otherwise → mark the analysis "running"                              │
    └────────────────────────────────────────────────────────────────────────┘
      engine: evaluate every position (≈ 40 s; NO transaction held open)
    ┌ tx 2: replace evaluations + classifications, mark "succeeded"           ┐
    └ (on failure: mark "failed" with the error, then re-raise)               ┘

Every step is idempotent: re-running a game produces the same rows, never duplicates.
"Fresh" means the analysed moves_hash still equals the game's (ADR-017); if the game's
moves change later, the next run re-analyses it in place.

Queueing (ADR-025): `analyse_game` jobs carry only the game id, deduplicated per game.
The engine config is chosen by the worker that runs the job, because only a running
engine knows its exact version.

"Analyse all" (ADR-028): one `analyse_player` job, which a worker expands into an
`analyse_game` job (bulk priority) for each of the player's games its config hasn't
analysed. "Stop" cancels the bulk jobs still queued; running ones finish.
"""

import time
from dataclasses import asdict, dataclass
from enum import StrEnum

import structlog
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.classification import moves as classifier
from chess_analytics.engine.base import Engine, EngineResult
from chess_analytics.engine.game import evaluate_game
from chess_analytics.services.quotas import Quota, enforce
from chess_analytics.storage.models.app import User
from chess_analytics.storage.repositories.analysis import (
    AnalysisRepository,
    ClassificationRow,
    GameToAnalyse,
)
from chess_analytics.storage.repositories.jobs import (
    PRIORITY_BACKGROUND,
    PRIORITY_BULK,
    PRIORITY_ON_DEMAND,
    JobRepository,
)
from chess_analytics.storage.repositories.queries import GameQueries

log = structlog.get_logger(__name__)

ANALYSE_JOB_TYPE = "analyse_game"
ANALYSE_PLAYER_JOB_TYPE = "analyse_player"


class GameNotFoundError(Exception):
    """No core game with this id."""


class Outcome(StrEnum):
    ANALYSED = "analysed"  # the engine ran
    RECLASSIFIED = "reclassified"  # stored evaluations re-labelled by a new classifier
    UP_TO_DATE = "up_to_date"  # nothing to do


@dataclass(frozen=True, slots=True)
class AnalysisSummary:
    game_id: int
    analysis_id: int
    config_id: int
    outcome: Outcome
    positions: int  # evaluated by the engine in this run (0 unless ANALYSED)
    seconds: float


def analyse_game(
    game_id: int, *, engine: Engine, session_factory: sessionmaker[Session]
) -> AnalysisSummary:
    started = time.monotonic()
    version = classifier.CLASSIFIER_VERSION

    def summary(analysis_id: int, config_id: int, outcome: Outcome, positions: int = 0):
        result = AnalysisSummary(
            game_id, analysis_id, config_id, outcome, positions, time.monotonic() - started
        )
        log.info("game_analysis_finished", **_fields(result))
        return result

    with session_factory.begin() as session:  # tx 1
        repo = AnalysisRepository(session)
        game = repo.game_to_analyse(game_id)
        if game is None:
            raise GameNotFoundError(f"game {game_id} not found")
        config_id = repo.get_or_create_config(engine.identity, engine.settings).id
        existing = repo.get_analysis(game_id, config_id)
        if (
            existing is not None
            and existing.status == "succeeded"
            and existing.moves_hash == game.moves_hash
        ):
            if repo.has_classifications(existing.id, version):
                return summary(existing.id, config_id, Outcome.UP_TO_DATE)
            rows = _classify(game, repo.load_evaluations(existing.id))
            repo.save_classifications(existing.id, version, rows)
            return summary(existing.id, config_id, Outcome.RECLASSIFIED)
        analysis_id = repo.mark_running(game_id, config_id, game.moves_hash)

    log.info(
        "game_analysis_started", game_id=game_id, config_id=config_id, plies=len(game.moves_uci)
    )
    try:
        results = [e.result for e in evaluate_game(engine, game.initial_fen, game.moves_uci)]
        rows = _classify(game, results)
    except Exception as exc:
        with session_factory.begin() as session:
            AnalysisRepository(session).mark_failed(analysis_id, f"{type(exc).__name__}: {exc}")
        raise

    with session_factory.begin() as session:  # tx 2
        repo = AnalysisRepository(session)
        repo.save_evaluations(analysis_id, results)
        repo.save_classifications(analysis_id, version, rows)
    return summary(analysis_id, config_id, Outcome.ANALYSED, positions=len(results))


def latest_games_needing_analysis(
    *,
    platform: str,
    username: str,
    limit: int,
    engine: Engine,
    session_factory: sessionmaker[Session],
) -> list[int] | None:
    """Ids of the player's newest games without a fresh analysis by this engine's
    config, newest first. None if the player is unknown."""
    with session_factory.begin() as session:
        player = GameQueries(session).find_player(platform=platform, username=username)
        if player is None:
            return None
        repo = AnalysisRepository(session)
        config_id = repo.get_or_create_config(engine.identity, engine.settings).id
        return repo.latest_games_needing_analysis(player.id, config_id=config_id, limit=limit)


def request_analysis(
    session_factory: sessionmaker[Session],
    game_id: int,
    *,
    priority: int = PRIORITY_ON_DEMAND,
    requested_by: int | None = None,
    per_day: int | None = None,
) -> tuple[int, bool]:
    """Queue an analysis of one game. Returns (job_id, created).

    Deduplicated per game: if one is already queued or running, that job is returned
    (and, if it was queued as background work, moved up to `priority`). With `per_day`,
    a new analysis counts toward the user's limit (QuotaExceededError).
    """
    with session_factory.begin() as session:
        if not AnalysisRepository(session).game_exists(game_id):
            raise GameNotFoundError(f"game {game_id} not found")
        jobs = JobRepository(session)
        job_id, created = _enqueue(jobs, game_id, priority, requested_by=requested_by)
        if created and requested_by is not None and per_day is not None:
            quota = Quota(requested_by, ANALYSE_JOB_TYPE, per_day, "game analyses", priority)
            enforce(jobs, quota)
        return job_id, created


def queue_latest_for_analysis(
    player_id: int, *, latest: int, engine: Engine, session_factory: sessionmaker[Session]
) -> list[int]:
    """Queue background analysis for those of the player's `latest` newest games that
    lack a fresh analysis by this engine's config (ADR-004). Returns their game ids."""
    if latest <= 0:
        return []
    with session_factory.begin() as session:
        repo = AnalysisRepository(session)
        config_id = repo.get_or_create_config(engine.identity, engine.settings).id
        game_ids = repo.latest_games_needing_analysis(
            player_id, config_id=config_id, limit=latest, among_latest=latest
        )
        jobs = JobRepository(session)
        for game_id in game_ids:
            _enqueue(jobs, game_id, PRIORITY_BACKGROUND)
    log.info("analysis_queued", player_id=player_id, games=len(game_ids), window=latest)
    return game_ids


# ------------------------------------------------------------ analyse all ---


@dataclass(frozen=True, slots=True)
class AnalysisProgress:
    total_games: int
    analysed_games: int  # fresh analysis with the current engine settings (ADR-034)
    queued: int  # analyse_game jobs waiting, of any priority
    running: int  # analyse_game jobs being analysed now
    expanding: bool  # an "Analyse all" request that no worker has expanded yet

    def as_dict(self) -> dict[str, int | bool]:
        return asdict(self)


def request_analyse_all(
    session_factory: sessionmaker[Session],
    *,
    platform: str,
    username: str,
    requested_by: int | None = None,
    per_day: int | None = None,
) -> tuple[int, bool] | None:
    """Queue the `analyse_player` job ("Analyse all"). Returns (job_id, created), or None
    if the player is unknown. Deduplicated per player like a sync. It runs ahead of other
    work (it only queues jobs, in about a second), so progress shows the backlog at once.
    The requester is kept in the payload too: the game analyses it queues are theirs, so
    only they can stop them (ADR-052)."""
    with session_factory.begin() as session:
        if GameQueries(session).find_player(platform=platform, username=username) is None:
            return None
        jobs = JobRepository(session)
        job, created = jobs.enqueue(
            ANALYSE_PLAYER_JOB_TYPE,
            {"platform": platform, "username": username}
            | ({} if requested_by is None else {"requested_by": requested_by}),
            dedup_key=_analyse_all_key(platform, username),
            requested_by=requested_by,
        )
        if created and requested_by is not None and per_day is not None:
            enforce(
                jobs,
                Quota(requested_by, ANALYSE_PLAYER_JOB_TYPE, per_day, '"Analyse all" requests'),
            )
        return job.id, created


def queue_all_for_analysis(
    *,
    platform: str,
    username: str,
    engine: Engine,
    session_factory: sessionmaker[Session],
    max_games: int | None = None,
    requested_by: int | None = None,
) -> list[int] | None:
    """Run by the worker for `analyse_player`: queue a bulk `analyse_game` job for every
    game of the player this engine's config hasn't analysed (the newest `max_games`, if
    given), newest first, on behalf of `requested_by`. Games already queued keep their job
    (and its higher priority). None if the player is unknown."""
    with session_factory.begin() as session:
        player = GameQueries(session).find_player(platform=platform, username=username)
        if player is None:
            return None
        player_id = player.id  # the row expires when the transaction commits
        if requested_by is not None and session.get(User, requested_by) is None:
            requested_by = None  # the account was deleted since: the work becomes the system's
        repo = AnalysisRepository(session)
        config_id = repo.get_or_create_config(engine.identity, engine.settings).id
        game_ids = repo.latest_games_needing_analysis(
            player_id, config_id=config_id, limit=max_games
        )
        jobs = JobRepository(session)
        for game_id in game_ids:
            _enqueue(jobs, game_id, PRIORITY_BULK, requested_by=requested_by)
    log.info("bulk_analysis_queued", player_id=player_id, games=len(game_ids))
    return game_ids


def cancel_analyse_all(
    session_factory: sessionmaker[Session],
    *,
    platform: str,
    username: str,
    requested_by: int | None = None,
) -> int | None:
    """ "Stop": cancel the player's bulk analyses still queued, and an "Analyse all" not yet
    expanded (only those `requested_by` this user, if given: one user can't stop another's,
    ADR-052). Running analyses finish; on-demand and after-sync analyses are kept (they
    have another priority). Returns how many game analyses were withdrawn, or None if the
    player is unknown."""
    with session_factory.begin() as session:
        player = GameQueries(session).find_player(platform=platform, username=username)
        if player is None:
            return None
        player_id = player.id
        jobs = JobRepository(session)
        jobs.cancel_queued([_analyse_all_key(platform, username)], requested_by=requested_by)
        game_ids = AnalysisRepository(session).player_game_ids(player_id)
        cancelled = jobs.cancel_queued(
            [_analyse_key(game_id) for game_id in game_ids],
            priority=PRIORITY_BULK,
            requested_by=requested_by,
        )
    log.info("bulk_analysis_cancelled", player_id=player_id, games=cancelled)
    return cancelled


def analysis_progress(
    session: Session, *, player_id: int, platform: str, username: str
) -> AnalysisProgress:
    repo, jobs = AnalysisRepository(session), JobRepository(session)
    game_ids = repo.player_game_ids(player_id)
    active = jobs.count_active([_analyse_key(game_id) for game_id in game_ids])
    expanding = sum(jobs.count_active([_analyse_all_key(platform, username)]).values()) > 0
    config_id = repo.current_config_id()
    return AnalysisProgress(
        total_games=len(game_ids),
        analysed_games=0
        if config_id is None
        else repo.count_fresh_analysed(player_id, config_id=config_id),
        queued=active["queued"],
        running=active["running"],
        expanding=expanding,
    )


def _analyse_key(game_id: int) -> str:
    return f"analyse:{game_id}"


def _analyse_all_key(platform: str, username: str) -> str:
    return f"analyse_all:{platform}:{username.lower()}"


def _enqueue(
    jobs: JobRepository, game_id: int, priority: int, *, requested_by: int | None = None
) -> tuple[int, bool]:
    job, created = jobs.enqueue(
        ANALYSE_JOB_TYPE,
        {"game_id": game_id},
        dedup_key=_analyse_key(game_id),
        priority=priority,
        requested_by=requested_by,
    )
    return job.id, created


def _classify(game: GameToAnalyse, results: list[EngineResult]) -> list[ClassificationRow]:
    verdicts = classifier.classify_moves(game.initial_fen, game.moves_uci, results)
    return [(v.ply, v.label.value, v.win_loss) for v in verdicts]


def _fields(result: AnalysisSummary) -> dict[str, object]:
    return {
        "game_id": result.game_id,
        "analysis_id": result.analysis_id,
        "config_id": result.config_id,
        "outcome": result.outcome.value,
        "positions": result.positions,
        "seconds": round(result.seconds, 1),
    }
