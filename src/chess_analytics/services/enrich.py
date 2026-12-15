"""Opponent profiles, for their country (ADR-033).

A country exists only on a player's profile, so it costs one request per opponent: about
2,400 for the main user's history, then a few per sync. After every sync the worker queues
one `enrich_players` job for the synced player. Each job fetches up to BATCH_SIZE profiles
one at a time (Chess.com rate-limits parallel requests), most recent opponents first, and
queues the next batch while any remain. Batches keep a job short (about a minute), so a
game someone asked to analyse never waits behind the whole history.

A profile is stored whole in raw.player_profiles; its country goes to core.players. Every
profile is checked once: unknown and closed accounts are recorded as checked, no country.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import structlog
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.ingestion.base import (
    GameSource,
    PlayerNotFoundError,
    SourceError,
    SourceUnavailableError,
)
from chess_analytics.ingestion.chesscom import mapping as chesscom_mapping
from chess_analytics.ingestion.lichess import mapping as lichess_mapping
from chess_analytics.storage.repositories.jobs import PRIORITY_BACKGROUND, JobRepository
from chess_analytics.storage.repositories.players import PlayerRepository
from chess_analytics.storage.repositories.queries import GameQueries
from chess_analytics.storage.repositories.raw import RawRepository

ENRICH_JOB_TYPE = "enrich_players"
BATCH_SIZE = 100  # ≈ 30–60 s of requests

# Per platform: a profile payload → its two-letter country code (or None).
COUNTRY_PARSERS: Mapping[str, Callable[[Mapping[str, Any]], str | None]] = {
    chesscom_mapping.PLATFORM: chesscom_mapping.profile_country,
    lichess_mapping.PLATFORM: lichess_mapping.profile_country,
}

log = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class EnrichResult:
    checked: int  # profiles checked in this batch
    with_country: int  # of which had a country
    more: bool  # opponents without a profile remain after this batch


def enrich_dedup_key(platform: str, username: str) -> str:
    return f"enrich:{platform}:{username.lower()}"


def queue_enrichment(
    session_factory: sessionmaker[Session], *, platform: str, username: str, continuation: bool
) -> None:
    """Queue a batch for this player. The one queued after a sync is deduplicated; the
    continuation a batch queues for itself is not, because the batch queuing it is still
    running under the shared key. A sync during a run can therefore start a second chain:
    both skip profiles already checked, so at worst a few are fetched twice."""
    with session_factory.begin() as session:
        JobRepository(session).enqueue(
            ENRICH_JOB_TYPE,
            {"platform": platform, "username": username},
            dedup_key=None if continuation else enrich_dedup_key(platform, username),
            priority=PRIORITY_BACKGROUND,
        )


def enrich_opponents(
    *,
    platform: str,
    username: str,
    source: GameSource,
    session_factory: sessionmaker[Session],
    batch_size: int | None = None,
) -> EnrichResult | None:
    """Check up to `batch_size` opponent profiles of a player. None if the player is
    unknown. Raises SourceUnavailableError if the platform stays down (each profile is
    committed as it's checked, so a retry continues where this stopped)."""
    parse_country = COUNTRY_PARSERS[platform]
    batch_size = batch_size or BATCH_SIZE  # read at call time, so tests can shrink it
    with session_factory() as session:
        player = GameQueries(session).find_player(platform=platform, username=username)
        if player is None:
            return None
        todo = PlayerRepository(session).opponents_without_profile(player.id, limit=batch_size + 1)
    checked = with_country = 0
    for opponent_id, opponent in todo[:batch_size]:
        country = None
        payload = None
        try:
            payload = source.get_profile(opponent).payload
            country = parse_country(payload)
        except PlayerNotFoundError:
            pass  # renamed or closed account: checked, no country
        except SourceUnavailableError:
            raise
        except SourceError:
            # An odd answer for this one profile: don't let it stop (or loop) the batch.
            log.warning("profile_unusable", player_id=opponent_id, exc_info=True)
        with session_factory.begin() as session:
            if payload is not None:
                RawRepository(session).store_profile(opponent_id, payload)
            PlayerRepository(session).set_profile(opponent_id, country_code=country)
        checked += 1
        with_country += country is not None
    result = EnrichResult(checked=checked, with_country=with_country, more=len(todo) > batch_size)
    log.info("profiles_checked", username=username, checked=checked,
             with_country=with_country, more=result.more)  # fmt: skip
    return result
