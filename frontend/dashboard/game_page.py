"""Game page: the game, its engine analysis (evaluation graph, labelled moves, accuracy),
and a button to analyse it when it hasn't been (or the analysis is out of date). Opened at
a move (?ply=…, e.g. from a move list), it starts with the study board (Phase 15)."""

import altair as alt
import streamlit as st

from dashboard import jobs, session, study
from dashboard.api import ApiError, NotFound
from dashboard.stats import LABEL_COLORS
from dashboard.tables import eval_frame, moves_frame

# Marked on the evaluation chart: Great moves and errors (ADR-034).
MARKED = ["great", "inaccuracy", "mistake", "blunder"]
MARK_COLORS = alt.Scale(domain=MARKED, range=[LABEL_COLORS[label] for label in MARKED])


def render() -> None:
    game_id = _game_id()
    if game_id is None:
        st.info("Open a game from the **Games** page.")
        return
    api = session.client()
    try:
        game = api.game(game_id)
    except NotFound:
        st.warning(f"Game {game_id} doesn't exist.")
        return
    except ApiError as exc:
        st.error(f"The API returned an error: {exc}")
        return
    try:
        analysis = api.analysis(game_id)
    except NotFound:
        analysis = None
    except ApiError as exc:
        st.error(f"Couldn't load the analysis: {exc}")
        return

    _header(game)
    job_key = f"analysis_job:{game_id}"
    jobs.show_result(job_key, "Analysis")
    if jobs.active(job_key):
        jobs.follow(job_key, "Analysis")
        return
    if not _analysis_ready(analysis, job_key, game_id):
        return
    mine = my_color(game, session.selection())
    colors = _shown_colors(mine)
    ply = _study_ply(len(game["moves"]))
    if ply is not None:
        study.render(game, analysis, ply, colors=colors, mine=mine)
    _accuracy(analysis)
    _evaluation(analysis, game["initial_fen"], colors)
    _moves(analysis, game["initial_fen"], colors)


def my_color(game: dict, selected: session.Selection | None) -> str | None:
    """The sidebar player's colour in this game, or None if they didn't play in it."""
    if selected is None:
        return None
    for color in ("white", "black"):
        if selected.is_me(game.get("platform", "chesscom"), game[color]["username"]):
            return color
    return None


def _shown_colors(mine: str | None) -> tuple[str, ...]:
    """Whose moves the chart, table and study board show: only yours by default."""
    if mine is None:  # someone else's game: both sides, nothing to filter
        return ("white", "black")
    both = st.toggle(
        "Show opponent's moves too",
        value=False,
        key="game:both_sides",
        help="By default only your moves are marked, listed and stepped through.",
    )
    return ("white", "black") if both else (mine,)


def _game_id() -> int | None:
    """A game just opened from a move list (it wins over an older ?id=), else the URL
    (?id=…, shareable), else the Games page selection."""
    raw = (
        st.session_state.pop("open_game", None)
        or st.query_params.get("id")
        or st.session_state.get("game_id")
    )
    try:
        game_id = int(raw)
    except (TypeError, ValueError):
        return None
    st.query_params["id"] = str(game_id)
    return game_id


def _study_ply(moves: int) -> int | None:
    """The move to study (?ply=…, or from the move list), or None for the plain game view."""
    raw = st.session_state.pop("study_ply", None) or st.query_params.get("ply")
    try:
        ply = int(raw)
    except (TypeError, ValueError):
        return None
    if not 1 <= ply <= moves:
        st.query_params.pop("ply", None)
        return None
    st.query_params["ply"] = str(ply)
    return ply


def _header(game: dict) -> None:
    white, black = game["white"], game["black"]
    result = {"white_win": "1–0", "black_win": "0–1", "draw": "½–½"}[game["result"]]
    st.header(f"{white['username']} ({white['rating_after'] or '?'}) {result} "
              f"{black['username']} ({black['rating_after'] or '?'})")  # fmt: skip
    st.caption(
        f"{game['end_time'][:10]} · {game['time_class']} {game['time_control']} · "
        f"{game['opening_name'] or 'unknown opening'} · {game['termination'] or ''} · "
        f"[view on {session.PLATFORMS.get(game.get('platform'), 'the site')}]({game['url']})"
    )


def _analysis_ready(analysis: dict | None, job_key: str, game_id: int) -> bool:
    """True if there is a usable analysis; otherwise explain why and offer to analyse."""
    if analysis is None:
        message, button = "This game hasn't been analysed yet.", "Analyse with Stockfish"
    elif analysis["status"] in ("pending", "running"):
        message, button = "An analysis of this game is running.", None
    elif analysis["status"] == "failed":
        message, button = f"The last analysis failed: {analysis['error']}", "Try again"
    elif not analysis["fresh"]:
        message, button = "The game changed since it was analysed.", "Analyse again"
    else:
        return True
    st.info(message)
    if button and st.button(button, type="primary"):
        jobs.start(job_key, lambda: session.client().request_analysis(game_id))
        st.rerun()
    elif button is None and st.button("Refresh"):
        st.rerun()
    return False


def _accuracy(analysis: dict) -> None:
    engine = analysis["engine"]
    left, right, info = st.columns(3)
    for column, side in ((left, "white"), (right, "black")):
        value = analysis["accuracy"].get(side)
        column.metric(f"{side.title()} accuracy", "–" if value is None else f"{value} %")
    info.caption(f"{engine['name']} {engine['version']} · {engine['nodes_per_position']:,} "
                 f"nodes per position · classifier v{analysis['classifier_version']}")  # fmt: skip


def _evaluation(analysis: dict, initial_fen: str, colors: tuple[str, ...]) -> None:
    st.subheader("Evaluation")
    evals = eval_frame(analysis["positions"], initial_fen)
    moves = moves_frame(analysis["moves"], initial_fen)
    shown = moves["label"].isin(MARKED) & moves["color"].isin(colors)
    marked = moves[shown].merge(evals, on="ply")
    line = (
        alt.Chart(evals)
        .mark_area(line=True, opacity=0.25)
        .encode(
            x=alt.X("ply:Q", title="Ply"),
            y=alt.Y("pawns:Q", scale=alt.Scale(domain=[-10, 10]), title="Pawns (White's view)"),
            tooltip=["ply", alt.Tooltip("pawns:Q", format="+.2f")],
        )
    )
    marks = (
        alt.Chart(marked)
        .mark_point(filled=True, size=90)
        .encode(
            x="ply:Q",
            y="pawns:Q",
            color=alt.Color("label:N", scale=MARK_COLORS, title=None),
            shape=alt.Shape("color:N", title="Played by"),
            tooltip=["move", "san", "label", alt.Tooltip("win_loss:Q", title="win % lost")],
        )
    )
    st.altair_chart(line + marks, width="stretch")
    st.caption(
        "Above 0 White is better. Capped at ±10 pawns; mate is shown as ±10. Great (!!): the "
        "only good move, found; it needs the current engine settings (two engine lines)."
    )


def _moves(analysis: dict, initial_fen: str, colors: tuple[str, ...]) -> None:
    st.subheader("Moves" if len(colors) == 2 else "Your moves")
    frame = moves_frame(analysis["moves"], initial_fen)
    frame = frame[frame["color"].isin(colors)]
    st.dataframe(
        frame.drop(columns="ply"),
        hide_index=True,
        width="stretch",
        column_config={
            "move": "No.",
            "san": "Move",
            "win_loss": st.column_config.NumberColumn("Win % lost", format="%.2f"),
        },
    )
