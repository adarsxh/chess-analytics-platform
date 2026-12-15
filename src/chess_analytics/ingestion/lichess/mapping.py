"""Lichess game JSON → platform-neutral `ParsedGame`.

All knowledge of Lichess's export format lives here. Facts checked on a real export
(Phase 18): `speed` is the time class; `clock` is {initial, increment} in seconds;
`players.<side>.rating` is the rating *before* the game and `ratingDiff` its change;
`status` says how the game ended and `winner` who won (absent for a draw); the PGN
carries [%clk] comments; `opening` holds the ECO code and name.

Result codes are translated into the shared vocabulary that Chess.com defined first
("win", "checkmated", "timeout", ...), so the analytics need no per-platform cases
(ADR-038). Lichess's `status` is kept unchanged in the raw payload.

Strict like the Chess.com mapper: inconsistencies raise InvalidGameError, games we
deliberately skip (variants, aborted games, games against the computer) raise
UnsupportedGameError.
"""

from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from chess_analytics.domain.game import (
    Color,
    GameResult,
    InvalidGameError,
    Outcome,
    ParsedGame,
    ParsedPlayer,
    TimeClass,
    UnsupportedGameError,
)
from chess_analytics.parsing.pgn import parse_pgn

PLATFORM = "lichess"
BASE_URL = "https://lichess.org"
SUPPORTED_VARIANTS = frozenset({"standard"})

SPEEDS = {
    "ultraBullet": TimeClass.BULLET,
    "bullet": TimeClass.BULLET,
    "blitz": TimeClass.BLITZ,
    "rapid": TimeClass.RAPID,
    "classical": TimeClass.CLASSICAL,
    "correspondence": TimeClass.DAILY,
}

# How a decisive game ended → the loser's shared result code.
LOSS_CODES = {
    "mate": "checkmated",
    "resign": "resigned",
    "outoftime": "timeout",  # flagged
    "timeout": "abandoned",  # left the game; the opponent claimed the win
    "noStart": "abandoned",  # never made a first move
    "cheat": "lose",
}
# How a drawn game ended → both players' shared result code.
DRAW_CODES = {
    "draw": "draw",  # agreement, repetition or the 50-move rule: Lichess doesn't say which
    "stalemate": "stalemate",
    "outoftime": "timevsinsufficient",  # flagged, but the opponent couldn't mate
    "insufficientMaterialClaim": "insufficient",
    "timeout": "agreed",  # opponent left; the draw was claimed
}
# Statuses of games that never finished.
UNFINISHED = frozenset({"created", "started", "aborted", "unknownFinish"})

PGN_RESULTS = {"1-0": GameResult.WHITE_WIN, "0-1": GameResult.BLACK_WIN,
               "1/2-1/2": GameResult.DRAW}  # fmt: skip


def to_parsed_game(payload: Mapping[str, Any]) -> ParsedGame:
    """Map one raw Lichess game. Raises GameRejectedError subclasses only."""
    variant = payload.get("variant")
    if variant not in SUPPORTED_VARIANTS:
        raise UnsupportedGameError(f"unsupported variant: {variant}")
    status = payload.get("status")
    if status in UNFINISHED:
        raise UnsupportedGameError(f"unfinished game: {status}")
    for side in ("white", "black"):
        player = payload.get("players", {}).get(side, {})
        if "aiLevel" in player:
            raise UnsupportedGameError("game against the Lichess computer")
        if "user" not in player:
            raise UnsupportedGameError("game against an anonymous player")
    try:
        return _map(payload)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise InvalidGameError(f"malformed Lichess game: {type(exc).__name__}: {exc}") from exc


def _map(payload: Mapping[str, Any]) -> ParsedGame:
    speed = payload["speed"]
    if speed not in SPEEDS:
        raise InvalidGameError(f"unknown speed {speed!r}")
    time_class = SPEEDS[speed]
    time_control, base_seconds, increment_seconds = _time_control(payload, time_class)
    is_daily = time_class is TimeClass.DAILY

    pgn = parse_pgn(
        payload["pgn"],
        base_seconds=None if is_daily else base_seconds,
        increment_seconds=None if is_daily else increment_seconds,
    )

    result = _result(payload.get("winner"))
    if PGN_RESULTS[pgn.headers["Result"]] is not result:
        raise InvalidGameError(
            f"result mismatch: JSON says {result}, PGN says {pgn.headers['Result']}"
        )
    sans = payload.get("moves", "").split()
    if sans != [move.san for move in pgn.moves]:
        raise InvalidGameError("the PGN's moves differ from the JSON's moves")

    codes = result_codes(payload["status"], result)
    opening = payload.get("opening") or {}
    return ParsedGame(
        platform=PLATFORM,
        platform_game_id=payload["id"],
        url=f"{BASE_URL}/{payload['id']}",
        rules="chess",
        time_class=time_class,
        time_control=time_control,
        base_seconds=base_seconds,
        increment_seconds=increment_seconds,
        rated=bool(payload["rated"]),
        start_time=_millis(payload["createdAt"]),
        end_time=_millis(payload["lastMoveAt"]),
        result=result,
        termination=pgn.headers.get("Termination"),
        initial_fen=pgn.initial_fen,
        final_fen=pgn.final_fen,
        moves=pgn.moves,
        moves_hash=pgn.moves_hash,
        source_eco=opening.get("eco"),
        source_opening_name=opening.get("name"),
        white=_player(payload["players"]["white"], Color.WHITE, result, codes[Color.WHITE]),
        black=_player(payload["players"]["black"], Color.BLACK, result, codes[Color.BLACK]),
    )


# ------------------------------------------------------------------ pieces ---


def result_codes(status: str, result: GameResult) -> dict[Color, str]:
    """Lichess's `status` → each side's shared result code."""
    if result is GameResult.DRAW:
        if status not in DRAW_CODES:
            raise InvalidGameError(f"unknown status {status!r} for a draw")
        return {Color.WHITE: DRAW_CODES[status], Color.BLACK: DRAW_CODES[status]}
    if status not in LOSS_CODES:
        raise InvalidGameError(f"unknown status {status!r} for a decisive game")
    white_won = result is GameResult.WHITE_WIN
    return {
        Color.WHITE: "win" if white_won else LOSS_CODES[status],
        Color.BLACK: LOSS_CODES[status] if white_won else "win",
    }


def _result(winner: Any) -> GameResult:
    if winner is None:
        return GameResult.DRAW
    if winner == "white":
        return GameResult.WHITE_WIN
    if winner == "black":
        return GameResult.BLACK_WIN
    raise InvalidGameError(f"unknown winner {winner!r}")


def _time_control(
    payload: Mapping[str, Any], time_class: TimeClass
) -> tuple[str, int | None, int | None]:
    """Live: "600+0" → base 600 s, increment 0. Correspondence: days per move, stored
    like Chess.com's daily games ("1/259200", base = seconds per move, no increment)."""
    if time_class is TimeClass.DAILY:
        days = payload.get("daysPerTurn")
        if days is None:
            return "-", None, None  # unlimited correspondence
        seconds = int(days) * 86400
        return f"1/{seconds}", seconds, None
    clock = payload["clock"]
    base, increment = int(clock["initial"]), int(clock["increment"])
    return f"{base}+{increment}", base, increment


def _millis(value: Any) -> datetime:
    return datetime.fromtimestamp(int(value) / 1000, tz=UTC)


def _player(
    side: Mapping[str, Any], color: Color, result: GameResult, result_code: str
) -> ParsedPlayer:
    user = side["user"]
    rating = side.get("rating")
    rating_after = None if rating is None else int(rating) + int(side.get("ratingDiff") or 0)
    return ParsedPlayer(
        color=color,
        platform_uuid=user["id"],  # the lower-cased username; it never changes
        username=user["name"],
        rating_after=rating_after,
        result_code=result_code,
        outcome=_outcome(color, result),
        source_accuracy=_accuracy((side.get("analysis") or {}).get("accuracy")),
    )


def _outcome(color: Color, result: GameResult) -> Outcome:
    if result is GameResult.DRAW:
        return Outcome.DRAW
    won = (result is GameResult.WHITE_WIN) == (color is Color.WHITE)
    return Outcome.WIN if won else Outcome.LOSS


def _accuracy(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        accuracy = Decimal(str(value))
    except InvalidOperation as exc:
        raise InvalidGameError(f"invalid accuracy {value!r}") from exc
    if not 0 <= accuracy <= 100:
        raise InvalidGameError(f"accuracy out of range: {value!r}")
    return accuracy


# ---------------------------------------------------------------- profiles ---

# Lichess flags are ISO 3166-1 alpha-2 codes, ISO 3166-2 subdivisions ("GB-ENG") and
# Lichess's own ("_earth", "_rainbow"). Subdivisions with a Chess.com region code map to
# it, so both platforms count England as England; other subdivisions count as their
# country; Lichess's own flags are not countries.
SUBDIVISIONS = {
    "GB-ENG": "XE",
    "GB-SCT": "XS",
    "GB-WLS": "XW",
    "ES-CT": "XC",
    "ES-PV": "XB",
    "ES-GA": "XG",
}


def profile_country(payload: Mapping[str, Any]) -> str | None:
    """The two-letter country code of a Lichess profile, or None if absent or unusual."""
    profile = payload.get("profile")
    if not isinstance(profile, Mapping):
        return None
    flag = profile.get("flag") or profile.get("country")  # "country" in older profiles
    if not isinstance(flag, str):
        return None
    if flag in SUBDIVISIONS:
        return SUBDIVISIONS[flag]
    code = flag.split("-", 1)[0]
    return code if len(code) == 2 and code.isascii() and code.isalpha() and code.isupper() else None
