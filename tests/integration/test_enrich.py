"""Opponent profiles and countries (ADR-033): fetching in batches, storing, the job chain,
and results by country."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.analytics.queries import Filters, PlayerAnalytics
from chess_analytics.domain.game import Color, Outcome, ParsedPlayer, TimeClass
from chess_analytics.ingestion.base import SourceError, SourceUnavailableError
from chess_analytics.services.analyse import analyse_game
from chess_analytics.services.enrich import enrich_opponents, queue_enrichment
from chess_analytics.storage.models.core import GamePlayer, Player
from chess_analytics.storage.models.ops import Job
from chess_analytics.storage.models.raw import PlayerProfile
from chess_analytics.storage.repositories.queries import GameQueries
from chess_analytics.storage.repositories.raw import RawRepository
from chess_analytics.worker.handlers import (
    PermanentJobError,
    RetryableJobError,
    handle_enrich_players,
)
from tests.fakes import FakeEngine, FakeGameSource

from .factories import store_game

pytestmark = pytest.mark.integration

ME = ParsedPlayer(Color.WHITE, "uuid-me", "Me", 1500, "win", Outcome.WIN, None)
START = datetime(2026, 10, 1, 12, tzinfo=UTC)


def country(code: str) -> dict:
    return {"country": f"https://api.chess.com/pub/country/{code}"}


def play(session_factory, opponent: str, *, day: int, outcome=Outcome.WIN,
         time_class=TimeClass.RAPID) -> int:  # fmt: skip
    """A game of mine against `opponent` on START + day."""
    them = ParsedPlayer(Color.BLACK, f"uuid-{opponent}", opponent, 1500,
                        "resigned", Outcome.LOSS, None)  # fmt: skip
    mine = ME
    if outcome is not Outcome.WIN:
        mine = ParsedPlayer(Color.WHITE, "uuid-me", "Me", 1500, outcome.value, outcome, None)
    return store_game(session_factory, white=mine, black=them, time_class=time_class,
                      end_time=START + timedelta(days=day))  # fmt: skip


def players(session_factory) -> dict[str, tuple[str | None, bool]]:
    """username → (country_code, checked) for my opponents."""
    with session_factory() as session:
        opponents = select(GamePlayer.player_id).where(GamePlayer.color == "black")
        rows = session.scalars(select(Player).where(Player.id.in_(opponents))).all()
        return {p.username: (p.country_code, p.profile_checked_at is not None) for p in rows}


def enrich(session_factory, source, *, batch_size=100):
    return enrich_opponents(platform="chesscom", username="Me", source=source,
                            session_factory=session_factory, batch_size=batch_size)  # fmt: skip


def jobs(session_factory) -> list[Job]:
    with session_factory() as session:
        return list(session.scalars(select(Job).order_by(Job.id)))


# ----------------------------------------------------------------- service ---


def test_batches_fetch_newest_opponents_first_and_record_every_outcome(session_factory) -> None:
    for day, name in enumerate(["oldest", "closed", "odd", "nocountry", "newest"]):
        play(session_factory, name, day=day)
    source = FakeGameSource(
        profiles={
            "newest": country("IN"),
            "nocountry": {"username": "nocountry"},
            "oldest": country("XE"),
        },
        profile_errors={"odd": SourceError("GET /player/odd returned unexpected status 403")},
    )  # "closed" has no profile at all: 404, like a closed account

    first = enrich(session_factory, source, batch_size=3)

    assert source.profiles_fetched == ["newest", "nocountry", "odd"]
    assert (first.checked, first.with_country, first.more) == (3, 1, True)
    second = enrich(session_factory, source, batch_size=3)
    assert source.profiles_fetched[3:] == ["closed", "oldest"]  # nothing fetched twice
    assert (second.checked, second.with_country, second.more) == (2, 1, False)
    assert players(session_factory) == {
        "newest": ("IN", True), "nocountry": (None, True), "odd": (None, True),
        "closed": (None, True), "oldest": ("XE", True),
    }  # fmt: skip
    with session_factory() as session:  # payloads kept whole; nothing stored for 404 / errors
        stored = session.scalars(select(PlayerProfile.payload)).all()
    assert sorted(p.get("country", "-") for p in stored) == [
        "-", country("IN")["country"], country("XE")["country"],
    ]  # fmt: skip
    idle = enrich(session_factory, source)  # every profile checked: nothing to do
    assert (idle.checked, idle.more, len(source.profiles_fetched)) == (0, False, 5)


def test_an_outage_stops_the_batch_but_keeps_what_was_checked(session_factory) -> None:
    for day, name in enumerate(["second", "first"]):
        play(session_factory, name, day=day)
    source = FakeGameSource(profiles={"first": country("DE")},
                            profile_errors={"second": SourceUnavailableError("503")})  # fmt: skip

    with pytest.raises(SourceUnavailableError):
        enrich(session_factory, source)

    assert players(session_factory) == {"first": ("DE", True), "second": (None, False)}


def test_unknown_player_and_profile_versions(session_factory) -> None:
    source = FakeGameSource()
    assert enrich_opponents(platform="chesscom", username="nobody", source=source,
                            session_factory=session_factory) is None  # fmt: skip
    play(session_factory, "someone", day=0)
    with session_factory.begin() as session:
        opponent = GameQueries(session).find_player(platform="chesscom", username="someone").id
        raw = RawRepository(session)
        assert raw.store_profile(opponent, country("IN")) is True
        assert raw.store_profile(opponent, country("IN")) is False  # same version: seen again
        assert raw.store_profile(opponent, country("NP")) is True  # moved: a new version
    with session_factory() as session:
        assert len(session.scalars(select(PlayerProfile)).all()) == 2


# ------------------------------------------------------------- job chain ---


def test_a_batch_queues_the_next_until_none_remain(session_factory, monkeypatch) -> None:
    for day in range(3):
        play(session_factory, f"opp{day}", day=day)
    source = FakeGameSource(profiles={f"opp{day}": country("FR") for day in range(3)})
    payload = {"platform": "chesscom", "username": "Me"}

    def handle() -> None:
        handle_enrich_players(payload, session_factory=session_factory,
                              source_factory=lambda platform: _Context(source))  # fmt: skip

    monkeypatch.setattr("chess_analytics.services.enrich.BATCH_SIZE", 2)
    handle()  # 2 of 3: queues a continuation, not deduplicated (see queue_enrichment)
    assert [(j.job_type, j.dedup_key) for j in jobs(session_factory)] == [("enrich_players", None)]
    handle()  # the last one: nothing more to queue
    assert len(jobs(session_factory)) == 1
    assert all(checked for _, checked in players(session_factory).values())


def test_after_sync_one_deduplicated_job_and_errors(session_factory) -> None:
    for _ in range(2):
        queue_enrichment(session_factory, platform="chesscom", username="Me", continuation=False)
    (job,) = jobs(session_factory)
    assert (job.job_type, job.dedup_key, job.priority) == ("enrich_players", "enrich:chesscom:me",
                                                           200)  # fmt: skip

    def handle(payload, source) -> None:
        handle_enrich_players(payload, session_factory=session_factory,
                              source_factory=lambda platform: _Context(source))  # fmt: skip

    with pytest.raises(PermanentJobError, match="invalid"):
        handle({"platform": "chesscom"}, FakeGameSource())
    with pytest.raises(PermanentJobError, match="not found"):
        handle({"platform": "chesscom", "username": "nobody"}, FakeGameSource())
    play(session_factory, "down", day=0)
    with pytest.raises(RetryableJobError, match="unavailable"):
        handle({"platform": "chesscom", "username": "Me"},
               FakeGameSource(profile_errors={"down": SourceUnavailableError("503")}))  # fmt: skip


class _Context:
    def __init__(self, source) -> None:
        self.source = source

    def __enter__(self):
        return self.source

    def __exit__(self, *exc) -> None:
        return None


# ------------------------------------------------------------- countries ---


@pytest.fixture
def stats(session_factory: sessionmaker[Session]):
    with session_factory() as session:
        yield PlayerAnalytics(session)


def test_results_by_country(session_factory, stats) -> None:
    india_win = play(session_factory, "in1", day=0)
    play(session_factory, "in2", day=1, outcome=Outcome.DRAW)
    play(session_factory, "de1", day=2, outcome=Outcome.LOSS, time_class=TimeClass.BLITZ)
    play(session_factory, "closed", day=3)  # no profile: checked, no country
    source = FakeGameSource(profiles={"in1": country("IN"), "in2": country("IN"),
                                      "de1": country("DE")})  # fmt: skip
    enrich(session_factory, source)
    play(session_factory, "later", day=4)  # a new opponent, not fetched yet
    analyse_game(india_win, engine=FakeEngine(), session_factory=session_factory)
    with session_factory() as session:
        me = GameQueries(session).find_player(platform="chesscom", username="Me").id

    result = stats.countries(me)

    assert result["coverage"] == {"games": 5, "with_country": 3, "not_checked_yet": 1}
    rows = {r["country_code"]: r for r in result["countries"]}
    assert [r["country_code"] for r in result["countries"]] == ["IN", "DE"]  # most played first
    india = rows["IN"]
    assert (india["country"], india["games"], india["wins"], india["draws"]) == ("India", 2, 1, 1)
    assert str(india["score_percent"]) == "75.0"
    assert india["analysed_games"] == 1 and india["accuracy"] is not None
    assert (rows["DE"]["losses"], rows["DE"]["analysed_games"], rows["DE"]["accuracy"]) == (
        1, 0, None,
    )  # fmt: skip

    rapid = stats.countries(me, Filters(time_class="rapid"))
    assert [r["country_code"] for r in rapid["countries"]] == ["IN"]
    assert stats.countries(me, Filters(since=date(2030, 1, 1)))["coverage"]["games"] == 0
