"""Lichess adapter: implements `GameSource` over the public API.

API reference: https://lichess.org/api
Facts checked against a real export (Phase 18, DATA_MODEL.md "Source facts"):
- games are exported as one NDJSON stream per user, filterable by creation time
  (`since`/`until`, milliseconds); every game has an 8-character `id`;
- there is no ETag. To keep `GameSource`'s monthly archives, each calendar month is
  one archive (a `since`/`until` window) starting from the account's creation month;
- user ids are the lower-cased username and never change (only the case can).

Re-syncs (ADR-038): a month fetched after it ended (plus a grace period for games still
running at midnight) is complete; its fetch is stored with the COMPLETE_ETAG, and asking
for that month again with this tag answers "not modified" without a request.

Everything Lichess-specific (URLs, JSON keys, NDJSON) stays in this module.
"""

import json
import re
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any, Self
from urllib.parse import urlencode

import httpx2
import structlog

from chess_analytics.config import Settings
from chess_analytics.ingestion.base import (
    ArchiveFetchResult,
    ArchiveRef,
    PlayerNotFoundError,
    SourceError,
    SourceGame,
    SourcePlayer,
    SourceProfile,
)
from chess_analytics.ingestion.http import RetryingHttp

PLATFORM = "lichess"
COMPLETE_ETAG = "lichess-month-complete"
# A live game created before midnight may finish after it: wait this long after the
# month ends before calling it complete.
COMPLETE_AFTER = timedelta(days=1)
# What each exported game includes besides the basics (all documented export options).
EXPORT_OPTIONS = {
    "pgnInJson": "true",  # the PGN, with [%clk] comments, next to the JSON
    "clocks": "true",
    "opening": "true",
    "accuracy": "true",  # Lichess's own accuracy, only for games it has analysed
    "sort": "dateAsc",
}

# Lichess usernames: 2-30 letters, digits, '_' and '-'. Validating also guarantees a
# username can never alter the request path.
_USERNAME = re.compile(r"^[A-Za-z0-9_-]{2,30}$")

log = structlog.get_logger(__name__)


class LichessClient:
    """A `GameSource` for Lichess. Use as a context manager so connections are closed."""

    platform = PLATFORM

    def __init__(
        self,
        http: httpx2.Client,
        *,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        # `now` is injectable so tests can say which months are complete.
        self._http = RetryingHttp(http, event="lichess_request_retry", sleep=sleep)
        self._now = now

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        transport: httpx2.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> Self:
        http = httpx2.Client(
            base_url=settings.lichess_base_url,
            headers={"User-Agent": settings.lichess_user_agent},
            timeout=settings.lichess_timeout_seconds,
            transport=transport,
        )
        return cls(http, sleep=sleep, now=now)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    # ------------------------------------------------------ GameSource methods ---

    def get_player(self, username: str) -> SourcePlayer:
        data = self._user(username)
        if data.get("disabled"):
            raise PlayerNotFoundError(username)  # closed account: nothing to sync
        try:
            return SourcePlayer(platform=PLATFORM, username=data["username"])
        except KeyError as exc:
            raise SourceError(f"unexpected user response for {username}: {exc!r}") from exc

    def get_profile(self, username: str) -> SourceProfile:
        # Closed accounts answer {"id", "username", "disabled": true}: kept as received,
        # they simply have no country.
        return SourceProfile(platform=PLATFORM, username=username, payload=self._user(username))

    def list_archives(self, username: str) -> list[ArchiveRef]:
        data = self._user(username)
        try:
            created = datetime.fromtimestamp(data["createdAt"] / 1000, tz=UTC)
        except (KeyError, TypeError, ValueError) as exc:
            raise SourceError(f"unexpected user response for {username}: {exc!r}") from exc
        month = date(created.year, created.month, 1)
        today = self._now().date()
        refs = []
        while month <= today:
            refs.append(ArchiveRef(month=month, url=_export_url(username, month)))
            month = _next_month(month)
        return refs

    def fetch_archive(self, archive: ArchiveRef, *, etag: str | None = None) -> ArchiveFetchResult:
        if etag == COMPLETE_ETAG:
            # No request is made: the 304 records "skipped, unchanged since complete".
            return ArchiveFetchResult(archive=archive, http_status=304, etag=COMPLETE_ETAG)

        fetched_at = self._now()
        response = self._http.get(archive.url, headers={"Accept": "application/x-ndjson"})
        if response.status_code != 200:
            status = response.status_code
            raise SourceError(f"GET {archive.url} returned unexpected status {status}")
        games = tuple(g for g in _ndjson_games(response.text, archive.url) if g is not None)
        month_end = datetime.combine(_next_month(archive.month), datetime.min.time(), UTC)
        complete = fetched_at >= month_end + COMPLETE_AFTER
        return ArchiveFetchResult(
            archive=archive,
            http_status=200,
            etag=COMPLETE_ETAG if complete else None,
            games=games,
        )

    # ---------------------------------------------------------------- HTTP ---

    def _user(self, username: str) -> dict[str, Any]:
        url = f"/api/user/{_path_username(username)}"
        response = self._http.get(url, headers={"Accept": "application/json"})
        if response.status_code == 404:
            raise PlayerNotFoundError(username)
        if response.status_code != 200:
            raise SourceError(f"GET {url} returned unexpected status {response.status_code}")
        try:
            data = response.json()
        except ValueError as exc:
            raise SourceError(f"GET {url} returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise SourceError(f"GET {url} returned JSON that is not an object")
        return data


# -------------------------------------------------------------------- helpers ---


def _path_username(username: str) -> str:
    if not _USERNAME.fullmatch(username):
        raise PlayerNotFoundError(username)  # no such account can exist
    return username.lower()


def _next_month(month: date) -> date:
    return date(month.year + month.month // 12, month.month % 12 + 1, 1)


def _millis(day: date) -> int:
    return int(datetime.combine(day, datetime.min.time(), UTC).timestamp() * 1000)


def _export_url(username: str, month: date) -> str:
    """The month's export: games created from its first millisecond to its last."""
    window = {"since": _millis(month), "until": _millis(_next_month(month)) - 1}
    return f"/api/games/user/{_path_username(username)}?{urlencode(window | EXPORT_OPTIONS)}"


def _ndjson_games(text: str, url: str) -> list[SourceGame | None]:
    games = []
    for line in text.splitlines():
        if not line.strip():
            continue  # Lichess may send blank keep-alive lines
        try:
            game = json.loads(line)
        except ValueError as exc:
            raise SourceError(f"GET {url} returned an invalid NDJSON line") from exc
        if not isinstance(game, dict):
            raise SourceError(f"GET {url} returned an NDJSON line that is not an object")
        games.append(_source_game(game))
    return games


def _source_game(game: dict[str, Any]) -> SourceGame | None:
    game_id = game.get("id")
    if not game_id or not isinstance(game_id, str):
        log.warning("lichess_game_without_id")
        return None
    return SourceGame(platform_game_id=game_id, payload=game)
