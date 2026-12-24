"""Response models: the API's public contract (what clients such as the dashboard see).

Kept separate from the database models on purpose: tables can change shape without
breaking clients, and nothing internal leaks out (e.g. lineage ids, worker names).
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Self

from pydantic import BaseModel, Field

from chess_analytics.storage.models.ops import Job

USERNAME_PATTERN = r"^[A-Za-z0-9_-]{1,50}$"  # Chess.com usernames

Platform = Literal["chesscom", "lichess"]
TimeClass = Literal["bullet", "blitz", "rapid", "classical", "daily"]
Outcome = Literal["win", "loss", "draw"]
JobStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]


# ------------------------------------------------------------------- jobs ---


class JobResponse(BaseModel):
    job_id: int
    job_type: str
    status: JobStatus
    payload: dict[str, Any]
    attempts: int
    max_attempts: int
    last_error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def from_job(cls, job: Job, **extra: Any) -> Self:
        """Build from a job row; `extra` fills fields a subclass adds (e.g. `created`)."""
        return cls(
            **extra,
            job_id=job.id,
            job_type=job.job_type,
            status=job.status,
            # Who asked is private (ADR-052): a repeat request may return another user's job.
            payload={k: v for k, v in job.payload.items() if k != "requested_by"},
            attempts=job.attempts,
            max_attempts=job.max_attempts,
            last_error=job.last_error,
            created_at=job.created_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
        )


class SyncRequestedResponse(JobResponse):
    created: bool = Field(description="False if an identical sync was already queued or running")


class AnalysisRequestedResponse(JobResponse):
    created: bool = Field(
        description="False if an analysis of this game was already queued or running"
    )


class AnalyseAllRequestedResponse(JobResponse):
    created: bool = Field(
        description='False if an "Analyse all" of this player was already queued or running'
    )


class AnalysisProgressResponse(BaseModel):
    total_games: int
    analysed_games: int = Field(description="Games with a fresh analysis (what the stats use)")
    queued: int = Field(description="Game analyses waiting for a worker")
    running: int = Field(description="Game analyses in progress")
    expanding: bool = Field(
        description='An "Analyse all" request is still being turned into game analyses'
    )


class AnalyseAllCancelledResponse(BaseModel):
    cancelled: int = Field(description="Queued game analyses withdrawn")


# ---------------------------------------------------------------- players ---


class Record(BaseModel):
    games: int
    wins: int
    losses: int
    draws: int


class PlayerResponse(BaseModel):
    platform: Platform
    username: str
    platform_uuid: str | None
    tracked: bool
    last_synced_at: datetime | None
    record: Record


# ------------------------------------------------------------------ games ---


class GameSummary(BaseModel):
    """One game from the requested player's point of view."""

    game_id: int
    platform_game_id: str
    url: str
    end_time: datetime
    time_class: TimeClass
    time_control: str
    rated: bool
    ply_count: int
    eco: str | None
    opening_name: str | None = Field(description="Approximate, from Chess.com's opening URL")
    color: Literal["white", "black"]
    outcome: Outcome
    result_code: str
    rating_after: int | None
    accuracy: Decimal | None
    opponent_username: str
    opponent_rating_after: int | None


class GamePage(BaseModel):
    items: list[GameSummary]
    total: int
    limit: int
    offset: int


class Side(BaseModel):
    username: str
    rating_after: int | None
    outcome: Outcome
    result_code: str
    accuracy: Decimal | None


class Move(BaseModel):
    ply: int
    san: str
    uci: str
    fen_after: str
    clock_ms: int | None
    time_spent_ms: int | None


class GameDetail(BaseModel):
    game_id: int
    platform: Platform
    platform_game_id: str
    url: str
    rules: str
    time_class: TimeClass
    time_control: str
    rated: bool
    start_time: datetime | None
    end_time: datetime
    result: Literal["white_win", "black_win", "draw"]
    termination: str | None
    eco: str | None
    opening_name: str | None
    initial_fen: str
    final_fen: str
    ply_count: int
    white: Side
    black: Side
    moves: list[Move]


# --------------------------------------------------------------- analysis ---

MoveLabel = Literal[
    "forced", "great", "best", "excellent", "good", "inaccuracy", "mistake", "blunder"
]


class EngineConfig(BaseModel):
    name: str
    version: str
    nodes_per_position: int
    threads: int
    hash_mb: int
    multipv: int


class EvaluatedPosition(BaseModel):
    """The engine's view of the position after `ply` moves (0 = the start position)."""

    ply: int
    score_cp: int | None = Field(description="White's point of view; null when mate_in is set")
    mate_in: int | None = Field(
        description="Moves to mate, + for White, − for Black; 0 = the side to move is mated"
    )
    best_move_uci: str | None = Field(description="Null when the game is over")
    pv_uci: list[str]
    depth: int


class ClassifiedMove(BaseModel):
    ply: int
    color: Literal["white", "black"] = Field(description="Who made the move")
    san: str
    uci: str
    label: MoveLabel
    win_loss: Decimal = Field(description="The mover's win-% loss, 0–100 (ADR-024)")


class GameAnalysisResponse(BaseModel):
    game_id: int
    analysis_id: int
    status: Literal["pending", "running", "succeeded", "failed"]
    fresh: bool = Field(description="False if the game's moves changed after this analysis")
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None
    engine: EngineConfig
    classifier_version: int | None
    accuracy: dict[Literal["white", "black"], Decimal | None] = Field(
        description="Each side's game accuracy (ADR-026); empty unless status is succeeded"
    )
    positions: list[EvaluatedPosition] = Field(description="Empty unless status is succeeded")
    moves: list[ClassifiedMove] = Field(description="Empty unless status is succeeded")


# ------------------------------------------------------------------ stats ---


class ResultRecord(Record):
    score_percent: Decimal | None = Field(
        description="Points per game in %: win 1, draw ½. Null without games"
    )


class OverviewStats(BaseModel):
    total: ResultRecord
    by_time_class: dict[TimeClass, ResultRecord]
    by_color: dict[Literal["white", "black"], ResultRecord]


class RatingPoint(BaseModel):
    platform: Platform  # ratings are per platform: never mixed (ADR-040)
    time_class: TimeClass
    day: date
    rating: int = Field(description="After the last rated game of the day")
    games: int = Field(description="Rated games that day")


class OpeningStats(ResultRecord):
    opening: str = Field(description="Family (default) or full name, from Chess.com")
    color: Literal["white", "black"]
    eco: str | None = Field(description="Most common ECO code in the group")


class Coverage(BaseModel):
    analysed_games: int
    total_games: int = Field(description="Games matching the filters")
    percent: Decimal | None


class QualitySummary(BaseModel):
    accuracy: Decimal | None = Field(description="Mean of game accuracies (ADR-026)")
    inaccuracies_per_game: Decimal | None
    mistakes_per_game: Decimal | None
    blunders_per_game: Decimal | None


class GameQuality(BaseModel):
    game_id: int
    end_time: datetime
    time_class: TimeClass
    color: Literal["white", "black"]
    outcome: Outcome
    accuracy: Decimal | None = Field(description="Ours: (mean + harmonic mean) / 2 (ADR-026)")
    source_accuracy: Decimal | None = Field(description="Chess.com's, when it provides one")
    moves: int
    inaccuracies: int
    mistakes: int
    blunders: int


class ListedGame(BaseModel):
    """One game in a list, from the player's side (ADR-046)."""

    game_id: int
    platform: Platform
    platform_game_id: str
    url: str
    end_time: datetime
    time_class: TimeClass
    time_control: str
    rated: bool
    ply_count: int
    eco: str | None
    opening_name: str | None
    color: Literal["white", "black"]
    outcome: Outcome
    result_code: str
    rating_after: int | None
    source_accuracy: Decimal | None = Field(description="The platform's, when it gives one")
    opponent_username: str
    opponent_rating_after: int | None
    analysed: bool = Field(description="Has a usable analysis; the fields below need one")
    accuracy: Decimal | None = Field(description="Ours (ADR-026)")
    great: int | None
    inaccuracies: int | None
    mistakes: int | None
    blunders: int | None


class GameList(BaseModel):
    games: list[ListedGame] = Field(description="Newest first")
    total: int = Field(description="Games matching the filters")
    limit: int
    offset: int


class MonthlyQuality(Coverage, QualitySummary):
    month: date = Field(description="First day of the calendar month (UTC)")


class MoveBucket(BaseModel):
    moves: int = Field(description="The player's analysed moves here (forced moves excluded)")
    accuracy: Decimal | None = Field(description="Over these moves, as for a game (ADR-026)")
    great_per_100: Decimal | None = Field(
        description="Per 100 of these moves; the labels add up to 100 (before rounding). "
        "Great needs the engine's second-best line (ADR-034): 0 for older analyses"
    )
    best_per_100: Decimal | None
    excellent_per_100: Decimal | None
    good_per_100: Decimal | None
    inaccuracies_per_100: Decimal | None
    mistakes_per_100: Decimal | None
    blunders_per_100: Decimal | None


class PhaseQuality(MoveBucket):
    phase: Literal["opening", "middlegame", "endgame"]


class PositionQuality(MoveBucket):
    position: Literal["winning", "equal", "losing"] = Field(
        description="Before the move, by the mover's win chance: ≥ 70 %, between, ≤ 30 %"
    )


class OpponentQuality(QualitySummary):
    band: Literal["much_lower", "lower", "similar", "higher", "much_higher"] = Field(
        description="Opponent minus player, estimated before the game (ADR-030): ≤ −25, "
        "−24…−10, ±9, 10…24, ≥ 25"
    )
    games: int = Field(description="Games with an estimate (not a first game in a time class)")
    wins: int
    draws: int
    losses: int
    score_percent: Decimal | None
    analysed_games: int = Field(description="The accuracy and error rates cover these")


class Weaknesses(BaseModel):
    by_phase: list[PhaseQuality]
    by_position: list[PositionQuality]
    by_opponent: list[OpponentQuality]


class ClockQuality(MoveBucket):
    clock: Literal["enough_time", "time_trouble"] = Field(
        description="Clock before the move: time trouble is under 10 % of the starting clock"
    )


class ThinkTimeQuality(MoveBucket):
    think_time: Literal["under_2s", "2_to_5s", "5_to_15s", "15_to_30s", "30s_plus"] = Field(
        description="Time spent on the move"
    )


class TimeTroubleRecord(BaseModel):
    clock: Literal["enough_time", "time_trouble"] = Field(
        description="time_trouble: the player's clock fell under 10 % of the starting clock "
        "after one of their moves, or they ran out of time"
    )
    games: int
    wins: int
    draws: int
    losses: int
    score_percent: Decimal | None


class TimeManagement(BaseModel):
    coverage: Coverage = Field(description="Timed games (daily left out) and how many analysed")
    by_clock: list[ClockQuality]
    by_think_time: list[ThinkTimeQuality]
    games: list[TimeTroubleRecord] = Field(description="All timed games, analysed or not")


class CountryCoverage(BaseModel):
    games: int = Field(description="Games matching the filters")
    with_country: int = Field(description="Of which the opponent's country is known")
    not_checked_yet: int = Field(
        description="Of which the opponent's profile hasn't been fetched yet (it is, in the "
        "background after each sync); the rest have no country (closed account, none set)"
    )


class CountryStats(QualitySummary):
    country_code: str = Field(description="ISO 3166-1 alpha-2, or Chess.com's own (XE England)")
    country: str = Field(description="English name")
    games: int
    wins: int
    draws: int
    losses: int
    score_percent: Decimal | None
    analysed_games: int = Field(description="The accuracy and error rates cover these")


class Countries(BaseModel):
    coverage: CountryCoverage
    countries: list[CountryStats] = Field(description="Most played first")


class ListedMove(BaseModel):
    game_id: int
    end_time: datetime
    time_class: TimeClass
    color: Literal["white", "black"] = Field(description="The player's colour")
    ply: int
    move_number: int
    san: str
    uci: str
    label: MoveLabel
    win_loss: Decimal = Field(description="Win % the move cost the player (ADR-024)")
    time_spent_ms: int | None
    clock_before_ms: int | None = Field(description="Clock when the player started thinking")
    best_move_uci: str | None = Field(description="The engine's best move in that position")
    opponent: str
    opponent_rating: int | None = Field(description="After the game (Chess.com)")


class MoveList(BaseModel):
    total: int = Field(description="All moves in this segment; `moves` holds up to `limit`")
    moves: list[ListedMove] = Field(description="Newest first")


class MoveExplanation(BaseModel):
    game_id: int
    ply: int
    label: MoveLabel
    headline: str = Field(description="One sentence: the main reason")
    details: list[str] = Field(description="Supporting facts: win chance, lines, what to play")
    motifs: list[str] = Field(
        description="Tactics found and confirmed by the engine's line, e.g. fork, "
        "hanging_piece, missed_win, only_move (ADR-036)"
    )


class ExplorerMove(BaseModel):
    uci: str
    san: str


class ExplorerNext(ExplorerMove):
    games: int
    wins: int
    draws: int
    losses: int
    score_percent: Decimal | None = Field(description="The player's score after this move")
    share_percent: Decimal = Field(description="Of the games reaching this position")


class Explorer(BaseModel):
    color: Literal["white", "black"]
    moves: list[ExplorerMove] = Field(description="The line so far, from the standard start")
    fen: str = Field(description="The position after it")
    your_turn: bool = Field(description="Whether the player is to move here")
    depth_limit: int = Field(description="How many half-moves deep the explorer goes")
    games: int = Field(description="The player's games (as `color`) reaching this position")
    wins: int
    draws: int
    losses: int
    score_percent: Decimal | None
    next: list[ExplorerNext] = Field(description="Moves played next, most played first")


class AccuracyStats(BaseModel):
    coverage: Coverage
    summary: QualitySummary
    games: list[GameQuality] = Field(description="Analysed games, newest first")


# ------------------------------------------------------------------ accounts ---


class Credentials(BaseModel):
    # A light check only: a real address is proven by an email, which comes with V5.
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    password: str = Field(min_length=1, max_length=128)


class SignedInResponse(BaseModel):
    token: str  # send as `Authorization: Bearer <token>`
    expires_at: datetime
    user_id: int
    email: str


class PasswordResetRequest(BaseModel):
    email: str = Field(max_length=320)


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str


class LinkedPlayer(BaseModel):
    """A saved account (ADR-039). `verified`: the user proved they own it (ADR-054)."""

    player_id: int
    platform: Platform
    username: str
    verified: bool = False


class ClaimRequest(BaseModel):
    platform: Platform
    username: str = Field(pattern=USERNAME_PATTERN)


class ClaimResponse(BaseModel):
    """A claim to own an account (ADR-054): put `code` in one of `fields` of the public
    profile, then check."""

    claim_id: int
    platform: Platform
    username: str
    status: Literal["pending", "verified"]
    code: str | None = Field(description="Only while pending")
    fields: list[str] = Field(description='Profile fields the code may go in, e.g. "Location"')
    expires_at: datetime
    checked_at: datetime | None
    verified_at: datetime | None
    found: bool | None = Field(
        default=None, description="After a check: whether the code was in the profile"
    )


class MeResponse(BaseModel):
    user_id: int
    email: str
    players: list[LinkedPlayer]


class LinkPlayerRequest(BaseModel):
    platform: Platform
    username: str = Field(pattern=USERNAME_PATTERN)


class LinkPlayerResponse(BaseModel):
    player: LinkedPlayer
    sync_job_id: int  # the first sync is queued at once
