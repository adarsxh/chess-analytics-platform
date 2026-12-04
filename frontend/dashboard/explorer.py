"""Opening explorer (ADR-037): walk through the openings of your own games, move by move.

From the start position, the table lists every move played next in your games (yours, or
your opponents' on their turn), how often, and your score after it. Selecting a move goes
one move deeper; ◀ goes back. By move order: transpositions are separate lines.
"""

import chess
import chess.svg
import pandas as pd
import streamlit as st

from dashboard import session
from dashboard.api import ApiError

MIN_GAMES = 5  # below this, a score is mostly noise: the table says so


def line_key(color: str) -> str:
    return f"explorer:{color}"


def render() -> None:
    st.subheader("Explore your openings")
    selected = session.selection()
    if selected is None:
        return
    color = st.segmented_control(
        "Your colour", ["white", "black"], default="white", format_func=str.title,
        key="explorer:color",
    ) or "white"  # fmt: skip
    moves: list[str] = st.session_state.setdefault(line_key(color), [])
    params = {**selected.params, "color": color, "moves": ",".join(moves)}
    try:
        data = session.stats(selected.username, "explorer", tuple(sorted(params.items())))
    except ApiError as exc:
        st.error(f"Couldn't load the explorer: {exc}")
        return
    board = chess.Board(data["fen"])
    last = chess.Move.from_uci(moves[-1]) if moves else None
    left, right = st.columns([2, 3])
    with left:
        st.image(chess.svg.board(board, orientation=color == "white", lastmove=last, size=360))
        back, start = st.columns(2)
        if back.button("◀ Back one move", disabled=not moves, key="explorer:back"):
            moves.pop()
            st.rerun()
        if start.button("⟲ Start position", disabled=not moves, key="explorer:start"):
            moves.clear()
            st.rerun()
    with right:
        st.markdown(f"**{line_text(data['moves'])}** · {data['games']:,} games · your score "
                    f"{_percent(data['score_percent'])}")  # fmt: skip
        if not data["next"]:
            st.caption("No game of yours went further than this.")
            return
        whose = (
            "Your move: what you played here"
            if data["your_turn"]
            else ("Their move: what your opponents played here")
        )
        st.caption(f"{whose}. Select a move to go deeper.")
        frame = next_frame(data["next"])
        picked = st.dataframe(
            frame.drop(columns="uci"), hide_index=True, width="stretch", on_select="rerun",
            selection_mode="single-row", key=f"explorer:table:{color}:{len(moves)}:{moves[-1:]}",
            column_config={
                "move": "Move",
                "games": "Games",
                "share": st.column_config.ProgressColumn("Played", format="%.0f %%",
                                                         min_value=0, max_value=100),
                "score": st.column_config.ProgressColumn("Your score", format="%.0f %%",
                                                         min_value=0, max_value=100),
                "record": "W / D / L",
            },
        )  # fmt: skip
        st.caption(f"Scores from fewer than {MIN_GAMES} games say little. The explorer goes "
                   f"{data['depth_limit'] // 2} moves deep.")  # fmt: skip
        if picked.selection.rows and len(moves) + 1 < data["depth_limit"]:
            moves.append(frame.iloc[picked.selection.rows[0]]["uci"])
            st.rerun()


def line_text(moves: list[dict]) -> str:
    """'1. e4 e5 2. Nf3', or 'Start position'."""
    if not moves:
        return "Start position"
    board = chess.Board()
    return board.variation_san([chess.Move.from_uci(m["uci"]) for m in moves])


def next_frame(rows: list[dict]) -> pd.DataFrame:
    """One row per next move, most played first, for the table."""
    records = [
        {"move": r["san"] + ("" if r["games"] >= MIN_GAMES else " ·"),
         "games": r["games"], "share": float(r["share_percent"]),
         "score": None if r["score_percent"] is None else float(r["score_percent"]),
         "record": f"{r['wins']} / {r['draws']} / {r['losses']}", "uci": r["uci"]}
        for r in rows
    ]  # fmt: skip
    return pd.DataFrame(records, columns=["move", "games", "share", "score", "record", "uci"])


def _percent(value) -> str:
    return "–" if value is None else f"{float(value):.0f} %"
