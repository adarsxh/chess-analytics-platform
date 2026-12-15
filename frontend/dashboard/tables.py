"""API JSON → pandas DataFrames shaped for charts and tables. Pure functions, no Streamlit."""

from typing import Any

import pandas as pd

TIME_CLASSES = ["bullet", "blitz", "rapid", "classical", "daily"]
COLORS = ["white", "black"]
OUTCOMES = ["wins", "draws", "losses"]


def results_frame(breakdown: dict[str, dict[str, Any]], order: list[str]) -> pd.DataFrame:
    """One row per (group, outcome) with a count: a stacked W/D/L bar per group."""
    rows = [
        {"group": group, "outcome": outcome, "games": breakdown[group][outcome]}
        for group in order
        if group in breakdown
        for outcome in OUTCOMES
    ]
    return pd.DataFrame(rows, columns=["group", "outcome", "games"])


def rating_frame(points: list[dict[str, Any]]) -> pd.DataFrame:
    frame = pd.DataFrame(points, columns=["platform", "time_class", "day", "rating", "games"])
    frame["platform"] = frame["platform"].astype(object).fillna("chesscom")  # older APIs
    frame["day"] = pd.to_datetime(frame["day"])
    return frame


def openings_frame(openings: list[dict[str, Any]]) -> pd.DataFrame:
    columns = ["opening", "color", "eco", "games", "wins", "draws", "losses", "score_percent"]
    frame = pd.DataFrame(openings, columns=columns)
    frame["score_percent"] = pd.to_numeric(frame["score_percent"])
    return frame


def accuracy_frame(games: list[dict[str, Any]]) -> pd.DataFrame:
    """One row per analysed game, oldest first, with ours and Chess.com's accuracy."""
    columns = ["game_id", "end_time", "time_class", "color", "outcome", "accuracy",
               "source_accuracy", "moves", "inaccuracies", "mistakes", "blunders"]  # fmt: skip
    frame = pd.DataFrame(games, columns=columns)
    frame["end_time"] = pd.to_datetime(frame["end_time"])
    for column in ("accuracy", "source_accuracy"):
        frame[column] = pd.to_numeric(frame[column])
    return frame.sort_values("end_time", ignore_index=True)


ERROR_KINDS = ["inaccuracies", "mistakes", "blunders"]


def monthly_frame(months: list[dict[str, Any]]) -> pd.DataFrame:
    """One row per month with at least one analysed game, oldest first. Months without
    analysed games have no accuracy, so they are left out rather than drawn as zero."""
    per_game = [f"{kind}_per_game" for kind in ERROR_KINDS]
    columns = ["month", "total_games", "analysed_games", "accuracy", *per_game]
    frame = pd.DataFrame(months, columns=columns)
    frame = frame[frame["analysed_games"] > 0].copy()
    frame["month"] = pd.to_datetime(frame["month"])
    for column in ("accuracy", *per_game):
        frame[column] = pd.to_numeric(frame[column])
    return frame.sort_values("month", ignore_index=True)


PHASES = ["opening", "middlegame", "endgame"]
POSITIONS = ["winning", "equal", "losing"]
BANDS = {
    "much_lower": "25+ lower",
    "lower": "10–24 lower",
    "similar": "within ±9",
    "higher": "10–24 higher",
    "much_higher": "25+ higher",
}

# Time management (ADR-031): API bucket names → display labels, in display order.
CLOCK = {"enough_time": "Enough time", "time_trouble": "Time trouble"}
THINK_TIMES = {"under_2s": "< 2 s", "2_to_5s": "2–5 s", "5_to_15s": "5–15 s",
               "15_to_30s": "15–30 s", "30s_plus": "30 s +"}  # fmt: skip


# Every label of a non-forced move, best to worst, as the API names them, and for display.
MOVE_KINDS = {
    "great": "Great",  # needs the engine's second-best line (ADR-034)
    "best": "Best",
    "excellent": "Excellent",
    "good": "Good",
    "inaccuracies": "Inaccuracy",
    "mistakes": "Mistake",
    "blunders": "Blunder",
}


# API names of the label counts → the stored label, as the move list asks for it.
MOVE_LABEL_IDS = {
    "great": "great",
    "best": "best",
    "excellent": "excellent",
    "good": "good",
    "inaccuracies": "inaccuracy",
    "mistakes": "mistake",
    "blunders": "blunder",
}


def label_mix_frame(rows: list[dict[str, Any]], key: str) -> pd.DataFrame:
    """One row per (bucket, label) with its share of the bucket's moves, best first, for a
    stacked bar. Buckets without moves are kept (shares 0) so every chart shows them all."""
    records = [
        {key: row[key], "label": label, "rank": rank,
         # .get: an API from before a label existed (e.g. great) simply has none of it
         "per_100": float(row.get(f"{kind}_per_100") or 0), "moves": row["moves"],
         "accuracy": float(row["accuracy"]) if row["accuracy"] is not None else None,
         # The raw bucket and stored label, kept for the move list when a bar is clicked.
         "bucket_id": row[key], "label_id": MOVE_LABEL_IDS[kind]}
        for row in rows
        for rank, (kind, label) in enumerate(MOVE_KINDS.items())
    ]  # fmt: skip
    columns = [key, "label", "rank", "per_100", "moves", "accuracy", "bucket_id", "label_id"]
    return pd.DataFrame(records, columns=columns)


def move_list_frame(moves: list[dict[str, Any]]) -> pd.DataFrame:
    """One row per listed move (Phase 15), newest first, ready for a table."""
    rows = [
        {
            "date": m["end_time"][:10],
            "opponent": f"{m['opponent']} ({m['opponent_rating'] or '?'})",
            "move": f"{m['move_number']}{'.' if m['color'] == 'white' else '...'} {m['san']}",
            "thought_s": None if m["time_spent_ms"] is None else m["time_spent_ms"] / 1000,
            "clock": _clock(m["clock_before_ms"]),
            "win_loss": float(m["win_loss"]),
            "game_id": m["game_id"],
            "ply": m["ply"],
        }
        for m in moves
    ]
    columns = ["date", "opponent", "move", "thought_s", "clock", "win_loss", "game_id", "ply"]
    return pd.DataFrame(rows, columns=columns)


def _clock(ms: int | None) -> str | None:
    """Clock as m:ss, e.g. 0:59."""
    if ms is None:
        return None
    seconds = max(0, ms) // 1000
    return f"{seconds // 60}:{seconds % 60:02d}"


def opponents_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """One row per opponent band, weakest opponents first, ready for a table."""
    frame = pd.DataFrame(rows, columns=["band", "games", "score_percent", "analysed_games",
                                        "accuracy", "blunders_per_game"])  # fmt: skip
    frame["band"] = frame["band"].map(BANDS)
    for column in ("score_percent", "accuracy", "blunders_per_game"):
        frame[column] = pd.to_numeric(frame[column])
    return frame


def flag(code: str) -> str:
    """The flag emoji of an ISO country code (two "regional indicator" letters). Chess.com's
    own codes (XE England, XX International) have none: a white flag instead."""
    if code.startswith("X"):
        return "🏳️"
    return "".join(chr(0x1F1E6 + ord(letter) - ord("A")) for letter in code)


def countries_frame(rows: list[dict[str, Any]], *, min_games: int) -> pd.DataFrame:
    """One row per country with at least `min_games` games, most played first."""
    columns = ["country_code", "country", "games", "wins", "draws", "losses", "score_percent",
               "analysed_games", "accuracy", "blunders_per_game"]  # fmt: skip
    frame = pd.DataFrame(rows, columns=columns)
    frame = frame[frame["games"] >= min_games].copy()
    frame["country"] = [f"{flag(c)} {name}" for c, name in
                        zip(frame["country_code"], frame["country"], strict=True)]  # fmt: skip
    for column in ("score_percent", "accuracy", "blunders_per_game"):
        frame[column] = pd.to_numeric(frame[column])
    return frame.reset_index(drop=True)


EVAL_CLAMP = 10  # pawns; beyond this the game is decided and the chart would flatten
LABEL_SYMBOLS = {"blunder": "??", "mistake": "?", "inaccuracy": "?!", "great": "!!", "best": "★",
                 "excellent": "!", "good": "", "forced": "□"}  # fmt: skip


def white_moves_first(initial_fen: str) -> bool:
    return initial_fen.split()[1] == "w"


def eval_frame(positions: list[dict[str, Any]], initial_fen: str) -> pd.DataFrame:
    """Evaluation after each ply in pawns, White's point of view, clamped to ±10.
    Mate counts as ±10; `mate_in 0` means the side to move at that ply is checkmated."""
    white_first = white_moves_first(initial_fen)
    rows = []
    for p in positions:
        if p["mate_in"] is None:
            pawns = max(-EVAL_CLAMP, min(EVAL_CLAMP, p["score_cp"] / 100))
        elif p["mate_in"] == 0:
            white_to_move = (p["ply"] % 2 == 0) == white_first
            pawns = -EVAL_CLAMP if white_to_move else EVAL_CLAMP
        else:
            pawns = EVAL_CLAMP if p["mate_in"] > 0 else -EVAL_CLAMP
        rows.append({"ply": p["ply"], "pawns": pawns})
    return pd.DataFrame(rows, columns=["ply", "pawns"])


def moves_frame(moves: list[dict[str, Any]], initial_fen: str) -> pd.DataFrame:
    """One row per move: '12.' or '12...', the move with its symbol, label and loss."""
    white_first = white_moves_first(initial_fen)
    rows = []
    for m in moves:
        # Full-move number: ply 1 is move 1 for White (or for Black, if Black starts).
        number = (m["ply"] + (0 if white_first else 1) + 1) // 2
        rows.append({
            "ply": m["ply"],
            "move": f"{number}." if m["color"] == "white" else f"{number}...",
            "color": m["color"],
            "san": f"{m['san']}{LABEL_SYMBOLS.get(m['label'], '')}",
            "label": m["label"],
            "win_loss": float(m["win_loss"]),
        })  # fmt: skip
    return pd.DataFrame(rows, columns=["ply", "move", "color", "san", "label", "win_loss"])
