"""Chess.com adapter: implements `GameSource` over the public data API.

API reference: https://www.chess.com/news/view/published-data-api
Facts verified against real responses in Phase 2 (DATA_MODEL.md, "Source facts"):
- every game has a `uuid` → used as platform_game_id;
- archive responses carry an ETag, and `If-None-Match` returns 304 when unchanged;
- requests made one at a time are not rate-limited; parallel requests may get 429
  (so the worker runs one Chess.com job at a time, ADR-053);
- 301 = moved: follow it (only within api.chess.com); 410 = gone for good: never retry.

Everything Chess.com-specific (URLs, JSON keys, status codes) stays in this module.
"""

import re
import time
from collections.abc import Callable
from datetime import date
from typing import Any, Self

import httpx2
import structlog

from chess_analytics.config import Settings
from chess_analytics.ingestion.base import (
    ArchiveFetchResult,
    ArchiveRef,
    PlayerClosedError,
    PlayerNotFoundError,
    SourceError,
    SourceGame,
    SourcePlayer,
    SourceProfile,
)
from chess_analytics.ingestion.http import MAX_ATTEMPTS, RetryingHttp

PLATFORM = "chesscom"
__all__ = ["MAX_ATTEMPTS", "PLATFORM", "ChessComClient"]

# Chess.com usernames are letters, digits, '_' and '-'. Validating also guarantees a
# username can never alter the request path (e.g. "../").
_USERNAME = re.compile(r"^[A-Za-z0-9_-]{1,50}$")
_ARCHIVE_MONTH = re.compile(r"/games/(\d{4})/(\d{2})$")

log = structlog.get_logger(__name__)


# --------------------------------------------------------------------- client ---


class ChessComClient:
    """A `GameSource` for Chess.com. Use as a context manager so connections are closed."""

    platform = PLATFORM

    def __init__(self, http: httpx2.Client, *, sleep: Callable[[float], None] = time.sleep):
        # The HTTP client is injected: production passes a real one (see from_settings),
        # tests pass one with a MockTransport. `sleep` is injectable so retry tests are instant.
        self._http = RetryingHttp(http, event="chesscom_request_retry", sleep=sleep)
        self._host = http.base_url.host  # redirects are followed only within it

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        transport: httpx2.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> Self:
        http = httpx2.Client(
            base_url=settings.chesscom_base_url,
            headers={"User-Agent": settings.chesscom_user_agent, "Accept": "application/json"},
            timeout=settings.chesscom_timeout_seconds,
            transport=transport,
            follow_redirects=True,  # Chess.com answers 301 for a URL that moved
            max_redirects=3,
        )
        return cls(http, sleep=sleep)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    # ------------------------------------------------------ GameSource methods ---

    def get_player(self, username: str) -> SourcePlayer:
        url = f"/player/{_path_username(username)}"
        data = self._get_json(url, not_found=PlayerNotFoundError(username), gone=username)
        try:
            return SourcePlayer(
                platform=PLATFORM,
                username=data["username"],
                platform_player_id=data.get("player_id"),
            )
        except (KeyError, TypeError) as exc:
            raise SourceError(f"unexpected profile response from {url}: {exc!r}") from exc

    def get_profile(self, username: str) -> SourceProfile:
        url = f"/player/{_path_username(username)}"
        data = self._get_json(url, not_found=PlayerNotFoundError(username), gone=username)
        return SourceProfile(platform=PLATFORM, username=username, payload=data)

    def list_archives(self, username: str) -> list[ArchiveRef]:
        url = f"/player/{_path_username(username)}/games/archives"
        data = self._get_json(url, not_found=PlayerNotFoundError(username), gone=username)
        try:
            refs = [ArchiveRef(month=_archive_month(u), url=u) for u in data["archives"]]
        except (KeyError, TypeError, ValueError) as exc:
            raise SourceError(f"unexpected archives response from {url}: {exc!r}") from exc
        return sorted(refs, key=lambda ref: ref.month)

    def fetch_archive(self, archive: ArchiveRef, *, etag: str | None = None) -> ArchiveFetchResult:
        headers = {"If-None-Match": etag} if etag else {}
        response = self._get(archive.url, headers=headers)
        if response.status_code == 304:
            # Some servers omit the ETag on 304; the one we sent is still current.
            new_etag = response.headers.get("etag", etag)
            return ArchiveFetchResult(archive=archive, http_status=304, etag=new_etag)
        if response.status_code == 410:  # this month will never have data: nothing in it
            log.warning("chesscom_archive_gone", url=archive.url)
            return ArchiveFetchResult(archive=archive, http_status=410, etag=None)

        data = self._json(response, archive.url, not_found=None)
        try:
            games = tuple(g for g in map(_source_game, data["games"]) if g is not None)
        except (KeyError, TypeError, AttributeError) as exc:
            raise SourceError(f"unexpected archive response from {archive.url}: {exc!r}") from exc
        return ArchiveFetchResult(
            archive=archive,
            http_status=response.status_code,
            etag=response.headers.get("etag"),
            games=games,
        )

    # ---------------------------------------------------------------- HTTP ---

    def _get(self, url: str, headers: dict[str, str] | None = None) -> httpx2.Response:
        response = self._http.get(url, headers=headers)
        if response.history and response.url.host != self._host:
            raise SourceError(f"GET {url} redirected away from {self._host}: {response.url}")
        return response

    def _get_json(
        self, url: str, *, not_found: SourceError, gone: str | None = None
    ) -> dict[str, Any]:
        """JSON from `url`; 404 raises `not_found`, and 410 a PlayerClosedError for `gone`."""
        response = self._get(url)
        if response.status_code == 410 and gone is not None:
            raise PlayerClosedError(gone)
        return self._json(response, url, not_found=not_found)

    @staticmethod
    def _json(
        response: httpx2.Response, url: str, *, not_found: SourceError | None
    ) -> dict[str, Any]:
        if response.status_code == 404 and not_found is not None:
            raise not_found
        if response.status_code != 200:
            raise SourceError(f"GET {url} returned unexpected status {response.status_code}")
        try:
            data = response.json()
        except ValueError as exc:
            raise SourceError(f"GET {url} returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise SourceError(f"GET {url} returned JSON that is not an object")
        return data


# -------------------------------------------------------------------- mapping ---


def _path_username(username: str) -> str:
    if not _USERNAME.fullmatch(username):
        # No such account can exist, so this is "not found" rather than a server error.
        raise PlayerNotFoundError(username)
    return username.lower()  # Chess.com usernames are case-insensitive


def _archive_month(url: str) -> date:
    match = _ARCHIVE_MONTH.search(url)
    if match is None:
        raise ValueError(f"not an archive URL: {url}")
    return date(int(match[1]), int(match[2]), 1)


def _source_game(game: dict[str, Any]) -> SourceGame | None:
    game_id = game.get("uuid")
    if not game_id:
        # Never seen in real data (0 of 2,413 games). Skip loudly rather than invent an id.
        log.warning("chesscom_game_without_uuid", url=game.get("url"))
        return None
    return SourceGame(platform_game_id=game_id, payload=game)
