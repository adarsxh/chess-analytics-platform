"""Study board (Phase 15, ADR-035): one position of a game, before a move, to think about.

The board shows the position the mover faced, from their side, with the move they played
as an arrow. The engine's best move, its line and the evaluation stay hidden until
"Show best move": you think first, then compare. ◀ / ▶ replay the game one move at a
time, or step through the engine's best line and the opponent's answer.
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


CHIPS = {"white": "⚪", "black": "⚫"}


def board_svg(
    position: StudyPosition, *, show_best: bool, size: int = 440, bottom: str | None = None
) -> str:
    """The position before the move: the move played, and the best move if shown.
    `bottom`: the colour shown at the bottom (yours); by default the side to move."""
    arrows = [chess.svg.Arrow(position.played.from_square, position.played.to_square,
                              color=PLAYED_COLOR)]  # fmt: skip
    if show_best and position.best is not None and position.best != position.played:
        arrows.append(chess.svg.Arrow(position.best.from_square, position.best.to_square,
                                      color=BEST_COLOR))  # fmt: skip
    orientation = position.board.turn if bottom is None else bottom == "white"
    return chess.svg.board(position.board, orientation=orientation, arrows=arrows,
                           size=size)  # fmt: skip


# ------------------------------------------------------------------ views ---
# What the board shows: a position of the game ("game", plies played: 0 = start), or a
# step into an engine line: "best" (the engine's line before the move studied) or "reply"
# (the opponent's best line after it). The studied move's own view is ("game", ply - 1).

STRIP_PLIES = 8  # moves shown on each side of the current one in the moves strip


def game_board(game: dict, plies: int) -> chess.Board:
    """The game's position after `plies` half-moves."""
    board = chess.Board(game["initial_fen"])
    for move in game["moves"][:plies]:
        board.push_uci(move["uci"])
    return board


def engine_line(analysis: dict, plies: int) -> list[str]:
    """The engine's best line (UCI) from the position after `plies` half-moves."""
    position = {p["ply"]: p for p in analysis["positions"]}.get(plies, {})
    return list(position.get("pv_uci") or [])


def line_base(mode: str, ply: int) -> int:
    """Where a line starts: before the studied move (best) or after it (reply)."""
    return ply - 1 if mode == "best" else ply


def view_board(
    game: dict, analysis: dict, ply: int, view: tuple[str, int]
) -> tuple[chess.Board, chess.Move | None]:
    """The board for a view, and the last move played to reach it (to highlight)."""
    mode, step = view
    if mode == "game":
        board = game_board(game, step)
        last = chess.Move.from_uci(game["moves"][step - 1]["uci"]) if step else None
        return board, last
    base = line_base(mode, ply)
    board = game_board(game, base)
    last = chess.Move.from_uci(game["moves"][ply - 1]["uci"]) if mode == "reply" else None
    for uci in engine_line(analysis, base)[:step]:
        last = chess.Move.from_uci(uci)
        board.push(last)
    return board, last


def view_limit(game: dict, analysis: dict, ply: int, mode: str) -> int:
    """The last step of a view: the game's last move, or the line's length."""
    if mode == "game":
        return len(game["moves"])
    return len(engine_line(analysis, line_base(mode, ply)))


def moves_strip(game: dict, current: int, studied: int) -> str:
    """The game's moves around the current one: '13. Nf3 Bd6 **14. Rc6** Qa5 …': the move
    that led to the position shown in bold, the studied move marked with ✱."""
    board = chess.Board(game["initial_fen"])
    centre = max(current, 1)
    words = []
    for ply, move in enumerate(game["moves"], start=1):
        played = chess.Move.from_uci(move["uci"])
        number, white = board.fullmove_number, board.turn == chess.WHITE
        san = board.san(played)
        board.push(played)
        if abs(ply - centre) > STRIP_PLIES:
            continue
        word = f"{number}. {san}" if white else (san if words else f"{number}... {san}")
        if ply == studied:
            word += " ✱"
        words.append(f"**{word}**" if ply == current else word)
    first, last = centre - STRIP_PLIES > 1, centre + STRIP_PLIES < len(game["moves"])
    return ("… " if first else "") + " ".join(words) + (" …" if last else "")


def evaluation_at(analysis: dict, plies: int, mine: str | None) -> str | None:
    """The engine's evaluation of the game's position after `plies` half-moves: from your
    side if you played the game ("+1.20 for you"), otherwise from White's."""
    position = {p["ply"]: p for p in analysis["positions"]}.get(plies)
    if position is None:
        return None
    sign = -1 if mine == "black" else 1
    whose = " for you" if mine else " (White's view)"
    if position.get("mate_in") is not None:
        if position["mate_in"] == 0:
            return "checkmate"
        mate = position["mate_in"] * sign
        return (f"mate in {mate}" if mate > 0 else f"mated in {-mate}") + whose
    if position.get("score_cp") is None:
        return None
    return f"{position['score_cp'] * sign / 100:+.2f}{whose}"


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
    game: dict,
    analysis: dict,
    ply: int,
    *,
    colors: tuple[str, ...] = ("white", "black"),
    mine: str | None = None,
) -> None:
    """`colors`: whose moves Back / Next step to (only yours by default on the game page).
    `mine`: your colour in this game, if you played it: the board then always shows your
    side at the bottom, with the players' names and colours above and below it."""
    position = study_position(game, analysis, ply)
    steps = stepped_plies(game, colors)
    key = f"study:show:{game['game_id']}:{ply}"
    show = st.session_state.get(key, False)
    view_key = f"study:view:{game['game_id']}:{ply}"
    home = ("game", ply - 1)  # the position before the studied move
    view = st.session_state.get(view_key, home)
    mover = position.mover.lower()
    st.subheader(f"Study: move {position.move_number} · {_whose_move(mover, mine)}")
    bottom = mine or mover
    top = "black" if bottom == "white" else "white"
    board, last = view_board(game, analysis, ply, view)
    turn = "white" if board.turn == chess.WHITE else "black"
    left, right = st.columns([3, 2])
    with left:
        st.markdown(player_strip(game, top, mine, to_move=turn == top))
        if view == home:
            st.image(board_svg(position, show_best=show, bottom=bottom))
        else:
            st.image(chess.svg.board(board, orientation=bottom == "white", lastmove=last,
                                     size=440))  # fmt: skip
        st.markdown(player_strip(game, bottom, mine, to_move=turn == bottom))
        _view_controls(game, analysis, ply, view, view_key, show=show, mine=mine)
    with right:
        if mine is not None:
            st.markdown(f"You are playing **{mine.title()}** {CHIPS[mine]}")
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
            line_buttons = st.columns(2)
            if line_buttons[0].button("▶ Play the best line", key=f"{key}:best",
                                      disabled=not engine_line(analysis, ply - 1)):  # fmt: skip
                st.session_state[view_key] = ("best", 1)
                st.rerun()
            if position.label in EXPLAINED[1:] and line_buttons[1].button(
                "▶ Play their answer", key=f"{key}:reply",
                disabled=not engine_line(analysis, ply),
            ):  # fmt: skip
                st.session_state[view_key] = ("reply", 0)
                st.rerun()
            if st.button("Hide best move", key=f"{key}:hide"):
                st.session_state[key] = False
                st.session_state[view_key] = home  # the lines give the answer away too
                st.rerun()
        else:
            st.caption("What would you play here? Think first, then compare.")
            if st.button("Show best move", type="primary", key=f"{key}:show"):
                st.session_state[key] = True
                st.rerun()
        before = [p for p in steps if p < ply]
        after = [p for p in steps if p > ply]
        # Jump to another move to study (yours only, by default): the studied move changes.
        mine_only = mine is not None and colors == (mine,)
        back, forward = st.columns(2)
        if back.button("⏮ My previous move" if mine_only else "⏮ Previous move",
                       disabled=not before, key=f"{key}:back", width="stretch"):  # fmt: skip
            _go_to(before[-1])
        if forward.button("My next move ⏭" if mine_only else "Next move ⏭",
                          disabled=not after, key=f"{key}:next", width="stretch"):  # fmt: skip
            _go_to(after[0])
        if st.button("Close the study board", key=f"{key}:close"):
            _go_to(None)
    st.caption(
        "Blue arrow: the move played. Green: the engine's best move, once shown. "
        "◀ / ▶ replay the game one move at a time; ✱ marks the move studied."
    )


EXPLAINED = ("great", "inaccuracy", "mistake", "blunder")


def _view_controls(game: dict, analysis: dict, ply: int, view: tuple[str, int],
                   view_key: str, *, show: bool, mine: str | None) -> None:  # fmt: skip
    """Under the board: one move back or forward (in the game, or in an engine line),
    back to the studied move, and where the board is now."""
    mode, step = view
    home = ("game", ply - 1)
    limit = view_limit(game, analysis, ply, mode)
    prev, nxt, back_home = st.columns(3)
    if prev.button("◀ Prev", disabled=step <= 0, key=f"{view_key}:prev"):
        st.session_state[view_key] = (mode, step - 1)
        st.rerun()
    if nxt.button("Next ▶", disabled=step >= limit, key=f"{view_key}:next"):
        st.session_state[view_key] = (mode, step + 1)
        st.rerun()
    if back_home.button("↩ Back to the move", disabled=view == home, key=f"{view_key}:home"):
        st.session_state[view_key] = home
        st.rerun()
    if mode == "game":
        st.caption(moves_strip(game, step, ply))
        hidden = step == ply - 1 and not show  # there, the evaluation gives the answer away
        value = None if hidden else evaluation_at(analysis, step, mine)
        if value is not None:
            st.caption(f"Evaluation here: {value}")
        return
    base = line_base(mode, ply)
    line = engine_line(analysis, base)
    name = "The engine's best line" if mode == "best" else "Their best answer"
    played = game_board(game, base).variation_san([chess.Move.from_uci(u) for u in line[:step]])
    st.caption(f"{name}, move {step} of {len(line)}: {played or 'start'}")


def _whose_move(mover: str, mine: str | None) -> str:
    if mine is None:
        return f"{mover.title()} to play"
    return f"your move ({mover.title()})" if mover == mine else f"opponent's move ({mover.title()})"


def player_strip(game: dict, color: str, mine: str | None, *, to_move: bool) -> str:
    """'⚫ Black · **name** (801) · you · to move': one player, beside their side of the
    board. The colour is also written out: a black disc is hard to see on a dark theme."""
    side = game[color]
    rating = f" ({side['rating_after']})" if side.get("rating_after") else ""
    tags = [" · you"] if color == mine else []
    if to_move:
        tags.append(" · to move")
    return f"{CHIPS[color]} {color.title()} · **{side['username']}**{rating}{''.join(tags)}"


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
