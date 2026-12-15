"""Lichess client against a mocked HTTP transport. No network: every response is
synthetic, shaped like the real API (checked in Phase 18)."""

import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from urllib.parse import parse_qs, urlparse

import httpx2
import pytest

from chess_analytics.config import Settings
from chess_analytics.ingestion.base import (
    ArchiveRef,
    PlayerNotFoundError,
    SourceError,
    SourceUnavailableError,
)
from chess_analytics.ingestion.http import MAX_ATTEMPTS
from chess_analytics.ingestion.lichess.client import COMPLETE_ETAG, LichessClient

BASE = "https://lichess.test"
CREATED_SEPT_2026 = int(datetime(2026, 9, 14, 12, tzinfo=UTC).timestamp() * 1000)
USER = {"id": "someone", "username": "SomeOne", "createdAt": CREATED_SEPT_2026}

Handler = Callable[[httpx2.Request], httpx2.Response]


class Recorder:
    def __init__(self) -> None:
        self.requests: list[httpx2.Request] = []
        self.sleeps: list[float] = []
        self.now = datetime(2026, 11, 20, tzinfo=UTC)

    def client(self, handler: Handler) -> LichessClient:
        def record(request: httpx2.Request) -> httpx2.Response:
            self.requests.append(request)
            return handler(request)

        settings = Settings(
            _env_file=None,
            database_url="postgresql+psycopg://u:p@localhost/db",
            lichess_base_url=BASE,
            lichess_user_agent="test-agent/1.0 (+https://example.test)",
        )
        return LichessClient.from_settings(
            settings,
            transport=httpx2.MockTransport(record),
            sleep=self.sleeps.append,
            now=lambda: self.now,
        )


@pytest.fixture
def rec() -> Recorder:
    return Recorder()


def ndjson(*games: dict) -> httpx2.Response:
    body = "\n".join(json.dumps(g) for g in games) + "\n"
    return httpx2.Response(200, text=body, headers={"Content-Type": "application/x-ndjson"})


def archive(rec: Recorder, month: date) -> ArchiveRef:
    client = rec.client(lambda r: httpx2.Response(200, json=USER))
    return next(a for a in client.list_archives("someone") if a.month == month)


# ------------------------------------------------------------------- users ---


def test_get_player_identifies_itself(rec: Recorder) -> None:
    player = rec.client(lambda r: httpx2.Response(200, json=USER)).get_player("SOMEONE")
    assert (player.platform, player.username, player.platform_player_id) == (
        "lichess", "SomeOne", None,
    )  # fmt: skip
    request = rec.requests[0]
    assert request.url.path == "/api/user/someone"
    assert request.headers["User-Agent"].startswith("test-agent/1.0")


@pytest.mark.parametrize(
    "response", [httpx2.Response(404), httpx2.Response(200, json=USER | {"disabled": True})]
)
def test_unknown_or_closed_player_is_not_found(rec: Recorder, response: httpx2.Response) -> None:
    with pytest.raises(PlayerNotFoundError):
        rec.client(lambda r: response).get_player("someone")


@pytest.mark.parametrize("username", ["../admin", "a", "x" * 31, "has space"])
def test_impossible_usernames_never_reach_the_network(rec: Recorder, username: str) -> None:
    with pytest.raises(PlayerNotFoundError):
        rec.client(lambda r: httpx2.Response(200, json=USER)).get_player(username)
    assert rec.requests == []


def test_closed_profile_is_kept_as_received(rec: Recorder) -> None:
    closed = {"id": "gone", "username": "Gone", "disabled": True}
    profile = rec.client(lambda r: httpx2.Response(200, json=closed)).get_profile("gone")
    assert profile.payload == closed


# ---------------------------------------------------------------- archives ---


def test_one_archive_per_month_since_the_account_was_created(rec: Recorder) -> None:
    archives = rec.client(lambda r: httpx2.Response(200, json=USER)).list_archives("someone")
    assert [a.month for a in archives] == [date(2026, 9, 1), date(2026, 10, 1), date(2026, 11, 1)]

    query = parse_qs(urlparse(archives[1].url).query)
    assert query["since"] == [str(int(datetime(2026, 10, 1, tzinfo=UTC).timestamp() * 1000))]
    assert query["until"] == [str(int(datetime(2026, 11, 1, tzinfo=UTC).timestamp() * 1000) - 1)]
    assert query["pgnInJson"] == query["clocks"] == query["opening"] == ["true"]


def test_months_roll_over_the_year(rec: Recorder) -> None:
    rec.now = datetime(2027, 1, 5, tzinfo=UTC)
    archives = rec.client(lambda r: httpx2.Response(200, json=USER)).list_archives("someone")
    assert archives[-2:] == [
        ArchiveRef(month=date(2026, 12, 1), url=archives[-2].url),
        ArchiveRef(month=date(2027, 1, 1), url=archives[-1].url),
    ]


def test_fetch_archive_reads_ndjson_games(rec: Recorder) -> None:
    oct_ = archive(rec, date(2026, 10, 1))
    result = rec.client(lambda r: ndjson({"id": "game0001"}, {"id": "game0002"})).fetch_archive(
        oct_
    )
    assert [g.platform_game_id for g in result.games] == ["game0001", "game0002"]
    assert rec.requests[-1].headers["Accept"] == "application/x-ndjson"


def test_finished_month_is_marked_complete_and_skipped_next_time(rec: Recorder) -> None:
    oct_ = archive(rec, date(2026, 10, 1))
    client = rec.client(lambda r: ndjson({"id": "game0001"}))
    first = client.fetch_archive(oct_)
    assert first.etag == COMPLETE_ETAG

    requests = len(rec.requests)
    again = client.fetch_archive(oct_, etag=first.etag)
    assert again.not_modified and again.etag == COMPLETE_ETAG
    assert len(rec.requests) == requests  # no request at all


def test_current_month_is_fetched_every_time(rec: Recorder) -> None:
    nov = archive(rec, date(2026, 11, 1))
    result = rec.client(lambda r: ndjson()).fetch_archive(nov)
    assert result.games == () and result.etag is None


def test_month_just_ended_waits_for_late_games(rec: Recorder) -> None:
    rec.now = datetime(2026, 12, 1, 6, tzinfo=UTC)  # 6 hours after November ended
    nov = archive(rec, date(2026, 11, 1))
    assert rec.client(lambda r: ndjson()).fetch_archive(nov).etag is None


def test_game_without_id_is_skipped(rec: Recorder) -> None:
    oct_ = archive(rec, date(2026, 10, 1))
    result = rec.client(lambda r: ndjson({"speed": "blitz"}, {"id": "game0001"})).fetch_archive(
        oct_
    )
    assert [g.platform_game_id for g in result.games] == ["game0001"]


@pytest.mark.parametrize("body", ["not json\n", "[1, 2]\n"])
def test_malformed_ndjson_raises_source_error(rec: Recorder, body: str) -> None:
    oct_ = archive(rec, date(2026, 10, 1))
    with pytest.raises(SourceError, match="NDJSON"):
        rec.client(lambda r: httpx2.Response(200, text=body)).fetch_archive(oct_)


# ------------------------------------------------------------------ retries ---


def test_rate_limit_waits_and_retries(rec: Recorder) -> None:
    oct_ = archive(rec, date(2026, 10, 1))
    replies = iter([httpx2.Response(429, headers={"Retry-After": "60"}), ndjson()])
    rec.client(lambda r: next(replies)).fetch_archive(oct_)
    assert rec.sleeps == [60.0]


def test_persistent_server_errors_become_unavailable(rec: Recorder) -> None:
    oct_ = archive(rec, date(2026, 10, 1))
    before = len(rec.requests)
    with pytest.raises(SourceUnavailableError):
        rec.client(lambda r: httpx2.Response(502)).fetch_archive(oct_)
    assert len(rec.requests) - before == MAX_ATTEMPTS
