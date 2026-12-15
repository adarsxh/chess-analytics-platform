"""Which adapter serves which platform: the one place that knows every GameSource."""

from contextlib import AbstractContextManager
from typing import Protocol

from chess_analytics.config import Settings
from chess_analytics.ingestion.base import GameSource
from chess_analytics.ingestion.chesscom.client import ChessComClient
from chess_analytics.ingestion.lichess.client import LichessClient


class _SourceClass(Protocol):
    platform: str

    def from_settings(self, settings: Settings) -> AbstractContextManager[GameSource]: ...


SOURCES: dict[str, _SourceClass] = {
    ChessComClient.platform: ChessComClient,
    LichessClient.platform: LichessClient,
}


class UnsupportedPlatformError(ValueError):
    pass


def open_source(platform: str, settings: Settings) -> AbstractContextManager[GameSource]:
    """A GameSource for `platform`, to use as a context manager."""
    source = SOURCES.get(platform)
    if source is None:
        raise UnsupportedPlatformError(f"unsupported platform: {platform}")
    return source.from_settings(settings)
