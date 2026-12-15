"""Overview page (the default): headline numbers, results, rating history."""

import altair as alt
import streamlit as st

from dashboard import insights, move_list, session
from dashboard.stats import OUTCOME_COLORS, load, time_axis
from dashboard.tables import COLORS, OUTCOMES, TIME_CLASSES, rating_frame, results_frame


def render() -> None:
    loaded = load("Overview", "rating-history", "accuracy", "weaknesses", "time", "openings")
    if loaded is None:
        return
    _headline(loaded["overview"], loaded["accuracy"])
    _findings(loaded.views)
    _results(loaded["overview"])
    _rating_history(loaded["rating-history"])


def _headline(overview: dict, accuracy: dict) -> None:
    total, summary, coverage = overview["total"], accuracy["summary"], accuracy["coverage"]
    columns = st.columns(4)
    columns[0].metric("Games", f"{total['games']:,}")
    columns[1].metric("Score", f"{total['score_percent']} %", help="Win = 1 point, draw = ½")
    columns[2].metric(
        "Accuracy",
        f"{summary['accuracy']} %" if summary["accuracy"] is not None else "–",
        help=f"Our own accuracy from Stockfish, not {session.platform_name()}'s",
    )
    columns[3].metric("Blunders / game", summary["blunders_per_game"] or "–")
    analysed = (
        "" if coverage["analysed_games"] == coverage["total_games"]
        else f" · accuracy from {coverage['analysed_games']:,} analysed games"
    )  # fmt: skip
    words = (("wins", "win"), ("draws", "draw"), ("losses", "loss"))
    record = " · ".join(_count(total[key], word) for key, word in words)
    st.caption(record + analysed)


def _count(n: int, word: str) -> str:
    plural = word + ("es" if word.endswith("s") else "s")
    return f"{n:,} {word if n == 1 else plural}"


def _findings(views: dict) -> None:
    """What stands out, in plain words, each with a way to look closer."""
    found = insights.findings(views)
    if not found:
        return
    st.subheader("What stands out")
    columns = st.columns(2)
    for i, finding in enumerate(found):
        with columns[i % 2].container(border=True):
            st.markdown(f"**{finding.title}**")
            st.markdown(finding.text)
            if st.button(f"{finding.link} →", key=f"finding:{i}", type="tertiary"):
                _open(finding)


def _open(finding: insights.Finding) -> None:
    from dashboard import navigation  # navigation imports this page: import late

    if finding.segment is not None:
        move_list.preselect(*finding.segment)
    st.switch_page(getattr(navigation, finding.page.upper()))


def _results(overview: dict) -> None:
    left, right = st.columns(2)
    for column, title, breakdown, order in (
        (left, "Results by time class", overview["by_time_class"], TIME_CLASSES),
        (right, "Results by colour", overview["by_color"], COLORS),
    ):
        column.subheader(title)
        frame = results_frame(breakdown, order)
        chart = (
            alt.Chart(frame)
            .mark_bar()
            .encode(
                x=alt.X(
                    "games:Q", stack="normalize", title="Share of games", axis=alt.Axis(format="%")
                ),  # fmt: skip
                y=alt.Y("group:N", sort=order, title=None),
                color=alt.Color("outcome:N", scale=OUTCOME_COLORS, sort=OUTCOMES, title=None),
                order=alt.Order("outcome_order:Q"),
                tooltip=["group", "outcome", "games"],
            )
            .transform_calculate(
                outcome_order="indexof(['wins', 'draws', 'losses'], datum.outcome)"
            )
        )
        column.altair_chart(chart, width="stretch")


def _rating_history(points: list[dict]) -> None:
    st.subheader("Rating history")
    if not points:
        st.caption("No rated games in this range.")
        return
    frame = rating_frame(points)
    # One rating at a time: each platform and time class has its own (different scales),
    # and lines of rarely played classes would otherwise cut straight across years without
    # games. Default: the most played. The platform is named only when there are several.
    several = frame["platform"].nunique() > 1
    frame["rating_of"] = [
        f"{session.PLATFORMS.get(p, p)} {tc}" if several else tc
        for p, tc in zip(frame["platform"], frame["time_class"], strict=True)
    ]
    played = frame.groupby("rating_of")["games"].sum().sort_values(ascending=False)
    choice = st.radio("Rating", list(played.index), horizontal=True,
                      label_visibility="collapsed", key="rating_time_class")  # fmt: skip
    st.altair_chart(rating_chart(frame[frame["rating_of"] == choice]), width="stretch")
    st.caption("One point per day played: the rating after that day's last rated game. "
               "Drag to pan, scroll to zoom, double-click to reset.")  # fmt: skip


RATING_MIN_SPAN = 100  # with one game (or a flat rating) the axis still shows ± 50


def rating_chart(frame) -> alt.Chart:
    """Rating over time. Zoom and pan move only the time axis; the rating axis stays fixed.

    Ratings are whole numbers: the axis never shows decimals, and a nearly flat history
    gets a span of at least RATING_MIN_SPAN (else one game's axis reads "1,701.000000")."""
    scale = alt.Scale(zero=False)
    if not frame.empty:
        low, high = int(frame["rating"].min()), int(frame["rating"].max())
        if high - low < RATING_MIN_SPAN:
            middle = (low + high) // 2
            scale = alt.Scale(domain=[middle - RATING_MIN_SPAN // 2, middle + RATING_MIN_SPAN // 2])
    return (
        alt.Chart(frame)
        .mark_line(point=alt.OverlayMarkDef(size=12))
        .encode(
            x=alt.X("day:T", title=None, axis=time_axis()),
            y=alt.Y("rating:Q", scale=scale, title="Rating", axis=alt.Axis(format="d")),
            tooltip=[alt.Tooltip("day:T", format="%d %b %Y"), "time_class", "rating", "games"],
        )
        .interactive(bind_y=False)
    )
