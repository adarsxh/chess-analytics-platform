"""The moves behind a clicked chart segment (Phase 15, ADR-035).

Clicking a segment of a label chart (e.g. Time → 30 s + → Blunder) selects it; this lists
those moves, newest first. Choosing one opens its game on the study board, at the
position before the move.
"""

from typing import Any

import streamlit as st

from dashboard import session
from dashboard.api import ApiError
from dashboard.stats import SEGMENT
from dashboard.tables import MOVE_KINDS, MOVE_LABEL_IDS, move_list_frame

LIMIT = 50
LABEL_NAMES = {MOVE_LABEL_IDS[kind]: name for kind, name in MOVE_KINDS.items()}


def selected_segment(event: Any) -> tuple[str, str] | None:
    """(bucket, label) of the clicked chart segment, or None if nothing is selected."""
    try:
        points = event["selection"][SEGMENT]
    except (KeyError, TypeError):
        return None
    if not points:
        return None
    return points[0]["bucket_id"], points[0]["label_id"]


PRESELECTED = "move_list:preselected"  # (dimension, bucket, label) chosen on the Overview


def preselect(dimension: str, bucket: str, label: str) -> None:
    """Open this segment's list on its page without a click on the chart (Overview links)."""
    st.session_state[PRESELECTED] = (dimension, bucket, label)


def preselected(dimension: str) -> tuple[str, str] | None:
    chosen = st.session_state.get(PRESELECTED)
    if chosen is None or chosen[0] != dimension:
        return None
    return chosen[1], chosen[2]


def render(event: Any, dimension: str, *, bucket_names: dict[str, str] | None = None) -> None:
    """Under a label chart: the moves of its clicked segment, if any."""
    segment = selected_segment(event)
    if segment is not None:
        st.session_state.pop(PRESELECTED, None)  # a click on the chart wins
    else:
        segment = preselected(dimension)
    if segment is None:
        return
    bucket, label = segment
    selected = session.selection()
    if selected is None:
        return
    params = {**selected.params, "dimension": dimension, "bucket": bucket, "label": label,
              "limit": str(LIMIT)}  # fmt: skip
    try:
        data = session.stats(selected.username, "moves", tuple(sorted(params.items())))
    except ApiError as exc:
        st.error(f"Couldn't load the moves: {exc}")
        return
    name = (bucket_names or {}).get(bucket, bucket.replace("_", " "))
    total = data["total"]
    shown = f" (the newest {len(data['moves'])})" if total > len(data["moves"]) else ""
    st.markdown(f"**{LABEL_NAMES[label]} · {name}**: {total:,} moves{shown}")
    if not total:
        return
    frame = move_list_frame(data["moves"])
    picked = st.dataframe(
        frame.drop(columns=["game_id", "ply"]),
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        key=f"moves:{dimension}:{bucket}:{label}",
        column_config={
            "date": "Date",
            "opponent": "Opponent",
            "move": "Your move",
            "thought_s": st.column_config.NumberColumn("Thought", format="%.1f s"),
            "clock": "Clock before",
            "win_loss": st.column_config.NumberColumn("Win % lost", format="%.1f"),
        },
    )
    st.caption("Select a move to study it on the board, at the position before you played it.")
    if picked.selection.rows:
        row = frame.iloc[picked.selection.rows[0]]
        open_on_board(int(row["game_id"]), int(row["ply"]))


def open_on_board(game_id: int, ply: int) -> None:
    from dashboard import navigation  # pages import this module: import late, no cycle

    st.session_state["open_game"] = game_id
    st.session_state["study_ply"] = ply
    st.switch_page(navigation.GAME)
