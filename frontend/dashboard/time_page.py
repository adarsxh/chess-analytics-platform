"""Time page: how the clock relates to errors and results (ADR-031).

Timed games only: daily games give each move a fresh allowance, so there is no clock to
run short of. Move statistics cover analysed games; game results cover all timed games.
"""

import streamlit as st

from dashboard.stats import errors_per_100_chart, load
from dashboard.tables import CLOCK, THINK_TIMES


def render() -> None:
    loaded = load("Time", "time")
    if loaded is None:
        return
    time = loaded["time"]
    if time["coverage"]["total_games"] == 0:
        st.info("No timed games match these filters (daily games have no single clock).")
        return
    _time_trouble(time)
    _errors(time)


def _time_trouble(time: dict) -> None:
    games = {row["clock"]: row for row in time["games"]}
    trouble, enough = games["time_trouble"], games["enough_time"]
    total = trouble["games"] + enough["games"]
    columns = st.columns(3)
    columns[0].metric(
        "Games in time trouble",
        f"{trouble['games']:,} ({trouble['games'] / total:.0%})",
        help="Your clock fell under 10 % of the starting clock (60 s in a 10-minute game), "
        "or you ran out of time",
    )
    columns[1].metric("Score in those games", _percent(trouble["score_percent"]))
    columns[2].metric("Score in the others", _percent(enough["score_percent"]))
    st.caption(
        f"{total:,} timed games: {trouble['wins']:,} won, {trouble['draws']:,} drawn and "
        f"{trouble['losses']:,} lost after reaching time trouble. Score: a win is 1, a draw ½."
    )


def _percent(value) -> str:
    return f"{value} %" if value is not None else "–"


def _errors(time: dict) -> None:
    st.subheader("Errors and the clock")
    coverage = time["coverage"]
    if not coverage["analysed_games"]:
        st.caption("No analysed timed games yet.")
        return
    left, right = st.columns(2)
    left.altair_chart(
        errors_per_100_chart(
            time["by_clock"], "clock", list(CLOCK), "By clock left", labels=CLOCK
        ),  # fmt: skip
        width="stretch",
    )
    right.altair_chart(
        errors_per_100_chart(
            time["by_think_time"],
            "think_time",
            list(THINK_TIMES),
            "By time spent on the move",
            labels=THINK_TIMES,
        ),  # fmt: skip
        width="stretch",
    )
    in_trouble = next(r for r in time["by_clock"] if r["clock"] == "time_trouble")["moves"]
    moves = sum(r["moves"] for r in time["by_clock"])
    st.caption(
        f"Per 100 of your moves, over {coverage['analysed_games']:,} analysed timed games "
        f"({coverage['percent']} % of them); {in_trouble:,} of {moves:,} moves were made in "
        "time trouble. Long thinks go with more errors partly because hard positions take "
        "longer: the chart shows where errors happen, not that thinking causes them. In time "
        "trouble the game is often already decided, which leaves little win chance to lose."
    )
