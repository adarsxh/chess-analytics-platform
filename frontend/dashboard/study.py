"""Study board (Phase 15, ADR-035): one position of a game, before a move, to think about.

The board shows the position the mover faced, from their side, with the move they played
as an arrow. The engine's best move, its line and the evaluation stay hidden until
"Show best move": you think first, then compare. Back / forward step through the game.
Drawn as SVG by python-chess; no custom JavaScript.
"""

from dataclasses import dataclass

import chess
import chess.svg
import streamlit as st

from dashboard import session
from dashboard.api import ApiError
from dashboard.stats import LABEL_COLORS
from dashboard.tables import LABEL_SYMBOLS

BEST_COLOR = LABEL_COLORS["best"]
PLAYED_COLOR = "#4c8bf5"  # blue: the move itself, whatever its label (the label is in text)
LINE_MOVES = 8  # of the engine's line shown


@dataclass(frozen=True)
class StudyPosition:
    ply: int
    board: chess.Board  # before the move
    played: chess.Move
    san: str  # the move played, in SAN
    label: str | None
    win_loss: float | None
    time_spent_ms: int | None
    clock_before_ms: int | None
    best: chess.Move | None
    best_line_san: str | None  # the engine's line from this position, in SAN
    score_cp: int | None  # before the move, White's view
    mate_in: int | None

    @property
    def mover(self) -> str:
        return "White" if self.board.turn == chess.WHITE else "Black"

    @property
    def move_number(self) -> str:
        return f"{self.board.fullmove_number}{'.' if self.board.turn == chess.WHITE else '...'}"


def study_position(game: dict, analysis: dict, ply: int) -> StudyPosition:
    """The position before move `ply` (1 = the first move), with what the board shows."""
    moves = game["moves"]
    board = chess.Board(game["initial_fen"])
    for move in moves[: ply - 1]:
        board.push_uci(move["uci"])
    played = chess.Move.from_uci(moves[ply - 1]["uci"])
    labelled = {m["ply"]: m for m in analysis["moves"]}.get(ply, {})
    position = {p["ply"]: p for p in analysis["positions"]}.get(ply - 1, {})
    best = position.get("best_move_uci")
    line = [chess.Move.from_uci(uci) for uci in (position.get("pv_uci") or [])[:LINE_MOVES]]
    clock_after, spent = moves[ply - 1].get("clock_ms"), moves[ply - 1].get("time_spent_ms")
    increment = _increment_ms(game)
    return StudyPosition(
        ply=ply,
        board=board,
        played=played,
        san=board.san(played),
        label=labelled.get("label"),
        win_loss=None if labelled.get("win_loss") is None else float(labelled["win_loss"]),
        time_spent_ms=spent,
        clock_before_ms=None if clock_after is None or spent is None or increment is None
        else clock_after + spent - increment,
        best=chess.Move.from_uci(best) if best else None,
        best_line_san=board.variation_san(line) if line else None,
        score_cp=position.get("score_cp"),
        mate_in=position.get("mate_in"),
    )  # fmt: skip


def board_svg(position: StudyPosition, *, show_best: bool, size: int = 440) -> str:
    """The board from the mover's side: the move played, and the best move if shown."""
    arrows = [chess.svg.Arrow(position.played.from_square, position.played.to_square,
                              color=PLAYED_COLOR)]  # fmt: skip
    if show_best and position.best is not None and position.best != position.played:
        arrows.append(chess.svg.Arrow(position.best.from_square, position.best.to_square,
                                      color=BEST_COLOR))  # fmt: skip
    return chess.svg.board(position.board, orientation=position.board.turn, arrows=arrows,
                           size=size)  # fmt: skip


def evaluation(position: StudyPosition) -> str:
    """The engine's evaluation before the move, from the mover's side ("+1.20", "mate in 3")."""
    sign = 1 if position.board.turn == chess.WHITE else -1
    if position.mate_in is not None:
        mate = position.mate_in * sign
        return f"mate in {mate}" if mate > 0 else f"mated in {-mate}"
    if position.score_cp is None:
        return "–"
    return f"{position.score_cp * sign / 100:+.2f}"


def render(
    game: dict, analysis: dict, ply: int, *, colors: tuple[str, ...] = ("white", "black")
) -> None:
    """`colors`: whose moves Back / Next step to (only yours by default on the game page)."""
    position = study_position(game, analysis, ply)
    steps = stepped_plies(game, colors)
    key = f"study:show:{game['game_id']}:{ply}"
    show = st.session_state.get(key, False)
    st.subheader(f"Study: move {position.move_number} · {position.mover} to play")
    left, right = st.columns([3, 2])
    left.image(board_svg(position, show_best=show))
    with right:
        symbol = LABEL_SYMBOLS.get(position.label or "", "")
        lost = "" if position.win_loss is None else f" · {position.win_loss:.1f} % win chance lost"
        st.markdown(f"Played **{position.san}{symbol}** ({position.label or 'not labelled'})"
                    f"{lost}")  # fmt: skip
        if position.time_spent_ms is not None:
            clock = ("" if position.clock_before_ms is None
                     else f", with {_clock(position.clock_before_ms)} on the clock")  # fmt: skip
            st.markdown(f"Thought for {position.time_spent_ms / 1000:.1f} s{clock}.")
        if show:
            _why(game["game_id"], position)
            if position.best is None:
                st.markdown("The engine has no best move here.")
            else:
                best_san = position.board.san(position.best)
                same = " (the move played)" if position.best == position.played else ""
                st.markdown(f"Best: **{best_san}**{same} · evaluation {evaluation(position)}")
                if position.best_line_san:
                    st.caption(f"Engine line: {position.best_line_san}")
            if st.button("Hide best move", key=f"{key}:hide"):
                st.session_state[key] = False
                st.rerun()
        else:
            st.caption("What would you play here? Think first, then compare.")
            if st.button("Show best move", type="primary", key=f"{key}:show"):
                st.session_state[key] = True
                st.rerun()
        before = [p for p in steps if p < ply]
        after = [p for p in steps if p > ply]
        back, forward, close = st.columns(3)
        if back.button("◀ Back", disabled=not before, key=f"{key}:back"):
            _go_to(before[-1])
        if forward.button("Next ▶", disabled=not after, key=f"{key}:next"):
            _go_to(after[0])
        if close.button("Close", key=f"{key}:close"):
            _go_to(None)
    st.caption("Blue arrow: the move played. Green: the engine's best move, once shown.")


EXPLAINED = ("great", "inaccuracy", "mistake", "blunder")


def _why(game_id: int, position: StudyPosition) -> None:
    """Why the move is an error or Great (ADR-036): only after "Show", it gives it away."""
    if position.label not in EXPLAINED:
        return
    try:
        why = session.client().explanation(game_id, position.ply)
    except ApiError as exc:
        st.caption(f"No explanation: {exc}")
        return
    box = st.success if position.label == "great" else st.warning
    box(f"**{why['headline']}**")
    for detail in why["details"]:
        if not detail.startswith("The engine's move was"):  # the "Best:" line below says it
            st.markdown(f"- {detail}")


def stepped_plies(game: dict, colors: tuple[str, ...]) -> list[int]:
    """The plies Back / Next visit: the moves made by `colors`."""
    white_first = game["initial_fen"].split()[1] == "w"
    return [
        ply for ply in range(1, len(game["moves"]) + 1)
        if ("white" if (ply % 2 == 1) == white_first else "black") in colors
    ]  # fmt: skip


def _go_to(ply: int | None) -> None:
    if ply is None:
        st.query_params.pop("ply", None)
    else:
        st.query_params["ply"] = str(ply)
    st.rerun()


def _increment_ms(game: dict) -> int | None:
    """The time control's increment in ms ("180+2" → 2000; "600" → 0); None if untimed."""
    control = game["time_control"]
    if "/" in control:  # daily: "1/86400", no single clock
        return None
    _, _, increment = control.partition("+")
    return int(increment or 0) * 1000


def _clock(ms: int) -> str:
    seconds = max(0, ms) // 1000
    return f"{seconds // 60}:{seconds % 60:02d}"
