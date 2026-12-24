"""Player statistics (ADR-026): results, rating history, openings, accuracy (per game and
per month), weaknesses (ADR-030), time management (ADR-031), opponent
countries (ADR-033), opening explorer (ADR-037).

Every endpoint takes the same filters, so a dashboard showing several of them describes
one consistent set of games. Accuracy and error statistics include their coverage: how
many of the filtered games have been analysed (ADR-004).

The same endpoints exist twice (ADR-040): for one player
(`/players/{username}/stats/...?platform=`) and for all the signed-in user's linked
accounts together (`/me/stats/...`). Only how the players are chosen differs.
"""

from collections.abc import Callable
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status

from chess_analytics.analytics.queries import Filters, OpeningGrouping, PlayerAnalytics
from chess_analytics.api.dependencies import CurrentUserDep, SessionDep
from chess_analytics.api.routes.players import PlatformParam, Username, player_or_404
from chess_analytics.api.schemas import (
    AccuracyStats,
    Countries,
    Explorer,
    GameList,
    MonthlyQuality,
    MoveLabel,
    MoveList,
    OpeningStats,
    Outcome,
    OverviewStats,
    RatingPoint,
    TimeClass,
    TimeManagement,
    Weaknesses,
)
from chess_analytics.storage.repositories.claims import ClaimRepository
from chess_analytics.storage.repositories.queries import GameQueries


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


# ------------------------------------------------------- whose games: scopes ---


def one_player(
    username: Username, session: SessionDep, platform: PlatformParam = "chesscom"
) -> list[int]:
    """`/players/{username}/stats`: that player on that platform."""
    return [player_or_404(GameQueries(session), platform, username).id]


def my_players(user: CurrentUserDep, session: SessionDep) -> list[int]:
    """`/me/stats`: every account the signed-in user *owns* (verified, ADR-054), on every
    platform. Saved profiles of other players never mix into "my" stats."""
    ids = ClaimRepository(session).verified_player_ids(user.id)
    if not ids:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="verify a chess account first")
    return ids


def build_router(prefix: str, scope: Callable[..., list[int]], tag: str) -> APIRouter:
    """The stats endpoints, for the players `scope` picks."""
    router = APIRouter(prefix=prefix, tags=[tag])
    Players = Annotated[list[int], Depends(scope)]

    @router.get("/overview", response_model=OverviewStats, summary="Wins, draws and losses")
    def overview(players: Players, session: SessionDep, filters: FiltersDep) -> OverviewStats:
        return OverviewStats(**PlayerAnalytics(session).overview(players, filters))

    @router.get(
        "/rating-history",
        response_model=list[RatingPoint],
        summary="Rating after the last rated game of each day, per platform and time class",
    )
    def rating_history(
        players: Players, session: SessionDep, filters: FiltersDep
    ) -> list[RatingPoint]:
        points = PlayerAnalytics(session).rating_history(players, filters)
        return [RatingPoint(**point) for point in points]

    @router.get(
        "/openings", response_model=list[OpeningStats], summary="Most played openings per colour"
    )
    def openings(
        players: Players,
        session: SessionDep,
        filters: FiltersDep,
        group_by: Annotated[
            OpeningGrouping, Query(description="`family` (e.g. Scotch Game) or full `name`")
        ] = "family",
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> list[OpeningStats]:
        rows = PlayerAnalytics(session).openings(players, filters, group_by=group_by, limit=limit)
        return [OpeningStats(**row) for row in rows]

    @router.get("/games", response_model=GameList, summary="The games, newest first, by page")
    def games(
        players: Players,
        session: SessionDep,
        filters: FiltersDep,
        outcome: Outcome | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> GameList:
        """With our accuracy and the player's label counts for analysed games (ADR-046)."""
        result = PlayerAnalytics(session).games(
            players, filters, outcome=outcome, limit=limit, offset=offset
        )
        return GameList(**result)

    @router.get(
        "/accuracy",
        response_model=AccuracyStats,
        summary="Accuracy and errors per analysed game, with coverage",
    )
    def accuracy(players: Players, session: SessionDep, filters: FiltersDep) -> AccuracyStats:
        return AccuracyStats(**PlayerAnalytics(session).game_quality(players, filters))

    @router.get(
        "/accuracy-by-month",
        response_model=list[MonthlyQuality],
        summary="Accuracy and errors per calendar month, with each month's coverage",
    )
    def accuracy_by_month(
        players: Players, session: SessionDep, filters: FiltersDep
    ) -> list[MonthlyQuality]:
        """Every month with games (UTC), oldest first. A month's accuracy is the mean of its
        analysed games' accuracies, as in `/accuracy`; `analysed_games` says how many."""
        rows = PlayerAnalytics(session).accuracy_by_month(players, filters)
        return [MonthlyQuality(**row) for row in rows]

    @router.get(
        "/weaknesses",
        response_model=Weaknesses,
        summary="Errors by game phase, by position, and results by opponent strength",
    )
    def weaknesses(players: Players, session: SessionDep, filters: FiltersDep) -> Weaknesses:
        """Phases and positions are per move (definitions: ADR-030), with error rates per
        100 moves because the buckets differ in size; opponent bands are per game."""
        return Weaknesses(**PlayerAnalytics(session).weaknesses(players, filters))

    @router.get(
        "/time",
        response_model=TimeManagement,
        summary="Errors by clock left and by think time, and results of games in time trouble",
    )
    def time_management(
        players: Players, session: SessionDep, filters: FiltersDep
    ) -> TimeManagement:
        """Timed games only (daily games have no single clock). Definitions: ADR-031."""
        return TimeManagement(**PlayerAnalytics(session).time_management(players, filters))

    @router.get(
        "/countries",
        response_model=Countries,
        summary="Results and accuracy by the opponent's country",
    )
    def countries(players: Players, session: SessionDep, filters: FiltersDep) -> Countries:
        """Countries come from opponents' profiles, fetched in the background after each
        sync; `coverage` says how many games have one yet. Countries are self-declared."""
        return Countries(**PlayerAnalytics(session).countries(players, filters))

    @router.get(
        "/moves",
        response_model=MoveList,
        summary="The player's moves in one chart segment, e.g. think time 30 s+ × blunder",
    )
    def moves(
        players: Players,
        session: SessionDep,
        filters: FiltersDep,
        dimension: Annotated[
            Literal["phase", "position", "clock", "think_time"],
            Query(description="Which grouping of the move charts"),
        ],
        bucket: Annotated[str, Query(description="e.g. middlegame, time_trouble, 30s_plus")],
        label: Annotated[MoveLabel, Query(description="e.g. blunder")],
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> MoveList:
        """Same definitions as /weaknesses and /time, so `total` matches the chart. Forced
        moves are never counted, so `label=forced` returns 422."""
        try:
            result = PlayerAnalytics(session).moves(
                players, filters, dimension=dimension, bucket=bucket, label=label, limit=limit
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
        players: Players,
        session: SessionDep,
        filters: FiltersDep,
        color: Annotated[Literal["white", "black"], Query(description="The player's colour")],
        moves: Annotated[str, Query(description="The line so far, UCI, comma-separated")] = "",
    ) -> Explorer:
        """By move order from the standard start (ADR-037); 422 for an illegal or too deep
        line."""
        line = [m for m in moves.split(",") if m]
        try:
            result = PlayerAnalytics(session).explorer(players, filters, color=color, moves=line)
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
        return Explorer(**result)

    return router


router = build_router("/players/{username}/stats", one_player, "stats")
me_router = build_router("/me/stats", my_players, "my stats")
