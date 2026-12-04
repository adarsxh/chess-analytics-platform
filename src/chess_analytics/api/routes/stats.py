"""Player statistics (ADR-026): results, rating history, openings, accuracy (per game and
per month), weaknesses (ADR-030), time management (ADR-031), opponent
countries (ADR-033), opening explorer (ADR-037).

Every endpoint takes the same filters, so a dashboard showing several of them describes
one consistent set of games. Accuracy and error statistics include their coverage: how
many of the filtered games have been analysed (ADR-004).
"""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status

from chess_analytics.analytics.queries import Filters, OpeningGrouping, PlayerAnalytics
from chess_analytics.api.dependencies import SessionDep
from chess_analytics.api.routes.players import PlatformParam, Username, player_or_404
from chess_analytics.api.schemas import (
    AccuracyStats,
    Countries,
    Explorer,
    MonthlyQuality,
    MoveLabel,
    MoveList,
    OpeningStats,
    OverviewStats,
    RatingPoint,
    TimeClass,
    TimeManagement,
    Weaknesses,
)
from chess_analytics.storage.repositories.queries import GameQueries

router = APIRouter(prefix="/players/{username}/stats", tags=["stats"])


def stats_filters(
    time_class: TimeClass | None = None,
    since: Annotated[date | None, Query(description="First day included (UTC)")] = None,
    until: Annotated[date | None, Query(description="Last day included (UTC)")] = None,
) -> Filters:
    if since is not None and until is not None and since > until:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail="`since` must not be after `until`"
        )
    return Filters(time_class=time_class, since=since, until=until)


FiltersDep = Annotated[Filters, Depends(stats_filters)]


def _player_id(session: SessionDep, username: str, platform: str) -> int:
    return player_or_404(GameQueries(session), platform, username).id


@router.get("/overview", response_model=OverviewStats, summary="Wins, draws and losses")
def overview(
    username: Username, session: SessionDep, filters: FiltersDep,
    platform: PlatformParam = "chesscom",
) -> OverviewStats:  # fmt: skip
    player_id = _player_id(session, username, platform)
    return OverviewStats(**PlayerAnalytics(session).overview(player_id, filters))


@router.get(
    "/rating-history",
    response_model=list[RatingPoint],
    summary="Rating after the last rated game of each day, per time class",
)
def rating_history(
    username: Username, session: SessionDep, filters: FiltersDep,
    platform: PlatformParam = "chesscom",
) -> list[RatingPoint]:  # fmt: skip
    player_id = _player_id(session, username, platform)
    return [RatingPoint(**p) for p in PlayerAnalytics(session).rating_history(player_id, filters)]


@router.get(
    "/openings", response_model=list[OpeningStats], summary="Most played openings per colour"
)
def openings(
    username: Username,
    session: SessionDep,
    filters: FiltersDep,
    platform: PlatformParam = "chesscom",
    group_by: Annotated[
        OpeningGrouping, Query(description="`family` (e.g. Scotch Game) or full `name`")
    ] = "family",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[OpeningStats]:
    player_id = _player_id(session, username, platform)
    rows = PlayerAnalytics(session).openings(player_id, filters, group_by=group_by, limit=limit)
    return [OpeningStats(**row) for row in rows]


@router.get(
    "/accuracy",
    response_model=AccuracyStats,
    summary="Accuracy and errors per analysed game, with coverage",
)
def accuracy(
    username: Username, session: SessionDep, filters: FiltersDep,
    platform: PlatformParam = "chesscom",
) -> AccuracyStats:  # fmt: skip
    player_id = _player_id(session, username, platform)
    return AccuracyStats(**PlayerAnalytics(session).game_quality(player_id, filters))


@router.get(
    "/accuracy-by-month",
    response_model=list[MonthlyQuality],
    summary="Accuracy and errors per calendar month, with each month's coverage",
)
def accuracy_by_month(
    username: Username, session: SessionDep, filters: FiltersDep,
    platform: PlatformParam = "chesscom",
) -> list[MonthlyQuality]:  # fmt: skip
    """Every month with games (UTC), oldest first. A month's accuracy is the mean of its
    analysed games' accuracies, as in `/accuracy`; `analysed_games` says how many that is."""
    player_id = _player_id(session, username, platform)
    rows = PlayerAnalytics(session).accuracy_by_month(player_id, filters)
    return [MonthlyQuality(**row) for row in rows]


@router.get(
    "/weaknesses",
    response_model=Weaknesses,
    summary="Errors by game phase, by position, and results by opponent strength",
)
def weaknesses(
    username: Username, session: SessionDep, filters: FiltersDep,
    platform: PlatformParam = "chesscom",
) -> Weaknesses:  # fmt: skip
    """Phases and positions are per move (definitions: ADR-030), with error rates per 100
    moves because the buckets differ in size; opponent bands are per game."""
    player_id = _player_id(session, username, platform)
    return Weaknesses(**PlayerAnalytics(session).weaknesses(player_id, filters))


@router.get(
    "/time",
    response_model=TimeManagement,
    summary="Errors by clock left and by think time, and results of games in time trouble",
)
def time_management(
    username: Username, session: SessionDep, filters: FiltersDep,
    platform: PlatformParam = "chesscom",
) -> TimeManagement:  # fmt: skip
    """Timed games only (daily games have no single clock). Definitions: ADR-031."""
    player_id = _player_id(session, username, platform)
    return TimeManagement(**PlayerAnalytics(session).time_management(player_id, filters))


@router.get(
    "/countries",
    response_model=Countries,
    summary="Results and accuracy by the opponent's country",
)
def countries(
    username: Username, session: SessionDep, filters: FiltersDep,
    platform: PlatformParam = "chesscom",
) -> Countries:  # fmt: skip
    """Countries come from opponents' profiles, fetched in the background after each sync;
    `coverage` says how many games have one yet. Countries are self-declared."""
    player_id = _player_id(session, username, platform)
    return Countries(**PlayerAnalytics(session).countries(player_id, filters))


@router.get(
    "/moves",
    response_model=MoveList,
    summary="The player's moves in one chart segment, e.g. think time 30 s+ × blunder",
)
def moves(
    username: Username,
    session: SessionDep,
    filters: FiltersDep,
    dimension: Annotated[
        Literal["phase", "position", "clock", "think_time"],
        Query(description="Which grouping of the move charts"),
    ],
    bucket: Annotated[str, Query(description="e.g. middlegame, time_trouble, 30s_plus")],
    label: Annotated[MoveLabel, Query(description="e.g. blunder")],
    platform: PlatformParam = "chesscom",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> MoveList:
    """Same definitions as /weaknesses and /time, so `total` matches the chart. Forced
    moves are never counted, so `label=forced` returns 422."""
    player_id = _player_id(session, username, platform)
    try:
        result = PlayerAnalytics(session).moves(
            player_id, filters, dimension=dimension, bucket=bucket, label=label, limit=limit
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    return MoveList(**result)


@router.get(
    "/explorer",
    response_model=Explorer,
    summary="Opening explorer: the moves played after a line in the player's games",
)
def explorer(
    username: Username,
    session: SessionDep,
    filters: FiltersDep,
    color: Annotated[Literal["white", "black"], Query(description="The player's colour")],
    moves: Annotated[str, Query(description="The line so far, UCI, comma-separated")] = "",
    platform: PlatformParam = "chesscom",
) -> Explorer:
    """By move order from the standard start (ADR-037); 422 for an illegal or too deep line."""
    player_id = _player_id(session, username, platform)
    line = [m for m in moves.split(",") if m]
    try:
        result = PlayerAnalytics(session).explorer(player_id, filters, color=color, moves=line)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    return Explorer(**result)
