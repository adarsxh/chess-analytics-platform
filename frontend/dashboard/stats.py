"""What every statistics page shares: loading its views and the common chart settings.

Each page asks only for the stats views it shows (ADR-026), so opening one page doesn't
compute the others. Responses are cached per player, view and filters (session.stats).
"""

from dataclasses import dataclass
from typing import Any

import altair as alt
import streamlit as st

from dashboard import session
from dashboard.api import ApiError, NotFound
from dashboard.tables import ERROR_KINDS, MOVE_KINDS, OUTCOMES, label_mix_frame

SEGMENT = "segment"  # the click selection on label charts; its value opens the move list
OUTCOME_COLORS = alt.Scale(domain=OUTCOMES, range=["#4c9a5b", "#9e9e9e", "#c4524a"])
# Move labels are an ordered scale, so a diverging palette: one green ramp for good moves
# (great, best, excellent),
# a neutral gray for "good", one red ramp for errors (light to dark = worse). Each ramp
# checked for monotone lightness, visible steps and contrast in light and dark themes.
LABEL_COLORS = {"great": "#1d6436", "best": "#3a9455", "excellent": "#7fbf8e",
                "good": "#9e9e9e", "inaccuracy": "#e8a598", "mistake": "#d0614f",
                "blunder": "#a8322a"}  # fmt: skip
ERROR_COLORS = alt.Scale(
    domain=ERROR_KINDS, range=[LABEL_COLORS[k] for k in ("inaccuracy", "mistake", "blunder")]
)
# Month and short year ("Jul '25") on ticks at the start of a month: the default labels name
# the year only at January, so a lone "July" doesn't say which year it is. Over a short range
# the ticks fall inside a month and show the day instead ("10 Nov"), not "Nov '26" repeated.
MONTH_YEAR = "%b '%y"
DAY_MONTH = "%d %b"


def time_axis() -> alt.Axis:
    return alt.Axis(
        labelExpr=f'date(datum.value) == 1 ? timeFormat(datum.value, "{MONTH_YEAR}")'
        f" : timeFormat(datum.value, '{DAY_MONTH}')"
    )


@dataclass(frozen=True)
class Loaded:
    username: str
    views: dict[str, Any]

    def __getitem__(self, view: str) -> Any:
        return self.views[view]


def load(title: str, *views: str) -> Loaded | None:
    """Fetch `views` for the sidebar's player and filters, or explain why there is nothing.

    "overview" is always fetched (it's cheap and cached): its total says whether any game
    matches the filters, so every page handles "no games" the same way.
    """
    selected = session.selection()
    if selected is None:
        st.info(
            f"Link your {session.platform_name()} account under *My accounts*, "
            f"or enter a username in the sidebar to see statistics."
        )
        return None
    params = tuple(sorted(selected.params.items()))
    try:
        fetched = {view: session.stats(selected.username, view, params)
                   for view in dict.fromkeys(("overview", *views))}  # fmt: skip
    except NotFound:
        st.warning(f"**{selected.username}** hasn't been synced yet.")
        return None
    except ApiError as exc:
        st.error(f"The API returned an error: {exc}")
        return None

    st.header(f"{title} · {selected.username}")
    if fetched["overview"]["total"]["games"] == 0:
        st.info("No games match these filters.")
        return None
    return Loaded(selected.username, fetched)


def label_mix_chart(
    rows: list[dict], key: str, order: list[str], title: str, *, labels: dict | None = None
) -> alt.Chart:
    """One 100 % bar per bucket, split into the six move labels from best (left) to
    blunder (right), so both ends line up across buckets and compare directly.
    `labels` renames bucket values for display (e.g. "under_2s" → "< 2 s")."""
    frame = label_mix_frame(rows, key)
    if labels is not None:
        frame[key] = frame[key].map(labels)
        order = [labels[name] for name in order]
    names = list(MOVE_KINDS.values())
    colors = alt.Scale(domain=names, range=list(LABEL_COLORS.values()))
    bucket = key.replace("_", " ").capitalize()
    segment = alt.selection_point(name=SEGMENT, fields=["bucket_id", "label_id"], on="click")
    return (
        alt.Chart(frame)
        .mark_bar()
        .encode(
            y=alt.Y(f"{key}:N", sort=order, title=None),
            x=alt.X(
                "per_100:Q", stack="zero", title="% of your moves", scale=alt.Scale(domain=[0, 100])
            ),
            color=alt.Color(
                "label:N",
                title=None,
                sort=names,
                scale=colors,
                legend=alt.Legend(orient="bottom", columns=3),
            ),
            order=alt.Order("rank:Q"),
            # The clicked segment stays bright, the rest fades: the list below is for it.
            opacity=alt.condition(segment, alt.value(1.0), alt.value(0.35)),
            tooltip=[
                alt.Tooltip(f"{key}:N", title=bucket),
                alt.Tooltip("label:N", title="Move"),
                alt.Tooltip("per_100:Q", title="% of these moves"),
                alt.Tooltip("moves:Q", title="Your moves"),
                alt.Tooltip("accuracy:Q", title="Accuracy %"),
            ],
        )
        .add_params(segment)
        # A height per bar, not in total: Streamlit 1.67 squeezes a fixed-height chart with
        # categories on the y axis to zero (seen in the browser; AppTest can't show it).
        .properties(title=title, height=alt.Step(36))
    )
