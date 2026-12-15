"""Opponents page: results by the opponent's country (ADR-033).

Countries come from opponents' profiles on the platform, fetched in the background after each
sync, so the page says how many games have one yet. Almost every game is against a new
opponent, so most countries have only a few games: a minimum filters out the noise.
"""

import altair as alt
import streamlit as st

from dashboard import session
from dashboard.stats import load
from dashboard.tables import countries_frame

MIN_GAMES = [1, 5, 10, 20, 50]
TOP = 15  # countries in the chart; the table lists them all


def render() -> None:
    loaded = load("Opponents", "countries")
    if loaded is None:
        return
    data = loaded["countries"]
    _coverage(data["coverage"])
    if not data["countries"]:
        return
    min_games = st.select_slider(
        "Minimum games per country", options=MIN_GAMES, value=10,
        help="With few games, a score says little: 1 win is 100 %.",
    )  # fmt: skip
    frame = countries_frame(data["countries"], min_games=min_games)
    if frame.empty:
        st.caption(f"No country has {min_games} games or more. Lower the minimum.")
        return
    st.altair_chart(score_chart(frame.head(TOP), overall=_overall(data["countries"])),
                    width="stretch")  # fmt: skip
    _table(frame)


def _coverage(coverage: dict) -> None:
    games, known, pending = coverage["games"], coverage["with_country"], coverage["not_checked_yet"]
    st.caption(
        f"The opponent's country is known for {known:,} of {games:,} games. Countries are "
        f"self-declared on {session.platform_name()} profiles."
    )
    if pending:
        st.info(
            f"{pending:,} games' opponents haven't been looked up yet. Their profiles are "
            "fetched in the background after each sync (newest first, about 100 a minute)."
        )


def _overall(rows: list[dict]) -> float:
    """Your score over every game with a known country: the chart's reference line."""
    games = sum(r["games"] for r in rows)
    points = sum(r["wins"] + r["draws"] / 2 for r in rows)
    return round(points * 100 / games, 1) if games else 0.0


def score_chart(frame, *, overall: float) -> alt.LayerChart:
    """Your score against each country's players, most played country on top, with your
    overall score as a reference line: bars to its right are countries you do well against."""
    order = frame["country"].tolist()
    bars = (
        alt.Chart(frame)
        .mark_bar(color="#4c8bf5")
        .encode(
            y=alt.Y("country:N", sort=order, title=None),
            x=alt.X("score_percent:Q", title="Your score %", scale=alt.Scale(domain=[0, 100])),
            tooltip=[
                alt.Tooltip("country:N", title="Country"),
                alt.Tooltip("games:Q", title="Games"),
                alt.Tooltip("wins:Q", title="Wins"),
                alt.Tooltip("draws:Q", title="Draws"),
                alt.Tooltip("losses:Q", title="Losses"),
                alt.Tooltip("score_percent:Q", title="Score %"),
                alt.Tooltip("accuracy:Q", title="Accuracy %"),
            ],
        )
    )
    games = bars.mark_text(align="left", dx=4, color="gray").encode(
        text=alt.Text("games:Q", format=",")
    )
    rule = (
        alt.Chart(alt.Data(values=[{"overall": overall}]))
        .mark_rule(strokeDash=[4, 4], color="gray")
        .encode(x="overall:Q", tooltip=[alt.Tooltip("overall:Q", title="Your overall score %")])
    )
    # A height per bar: a fixed total height collapses in Streamlit (see label_mix_chart).
    return (bars + games + rule).properties(
        title=f"Score by country (top {len(order)} by games; number = games; dashed = "
        f"your overall {overall} %)",
        height=alt.Step(26),
    )


def _table(frame) -> None:
    st.dataframe(
        frame.drop(columns="country_code"),
        hide_index=True,
        width="stretch",
        column_config={
            "country": "Country",
            "games": "Games",
            "wins": "Wins",
            "draws": "Draws",
            "losses": "Losses",
            "score_percent": st.column_config.ProgressColumn(
                "Score", format="%.1f %%", min_value=0, max_value=100
            ),
            "analysed_games": "Analysed",
            "accuracy": st.column_config.NumberColumn("Accuracy", format="%.1f %%"),
            "blunders_per_game": st.column_config.NumberColumn("Blunders / game", format="%.2f"),
        },
    )
