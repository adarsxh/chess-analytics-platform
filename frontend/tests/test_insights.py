"""The Overview's findings: each speaks only with enough data and a real difference."""

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from dashboard import insights, move_list, session
from dashboard.insights import findings


def record(games: int, score: str) -> dict:
    return {"games": games, "wins": 0, "draws": 0, "losses": 0, "score_percent": score}


def bucket(key: str, name: str, moves: int, blunders: str | None) -> dict:
    return {key: name, "moves": moves, "blunders_per_100": blunders}


TIME = {
    "games": [{"clock": "enough_time", **record(2000, "52.0")},
              {"clock": "time_trouble", **record(200, "29.0")}],
    "by_think_time": [bucket("think_time", "under_2s", 12000, "2.6"),
                      bucket("think_time", "30s_plus", 3000, "11.7")],
}  # fmt: skip
WEAKNESSES = {
    "by_phase": [bucket("phase", "opening", 20000, "4.1"), bucket("phase", "middlegame", 30000,
                 "7.5"), bucket("phase", "endgame", 100, "20.0")],
    "by_position": [bucket("position", "winning", 9000, "8.5"),
                    bucket("position", "equal", 50000, "5.8")],
}  # fmt: skip
OPENINGS = [
    {"opening": "Bishops Opening", "color": "black", "games": 50, "score_percent": "28.0"},
    {"opening": "Van t Kruijs Opening", "color": "black", "games": 41, "score_percent": "63.4"},
    {"opening": "Tiny Gambit", "color": "white", "games": 5, "score_percent": "100.0"},
]
OVERVIEW = {"by_color": {"white": record(1230, "51.9"), "black": record(1230, "48.9")}}
ALL = {"time": TIME, "weaknesses": WEAKNESSES, "openings": OPENINGS, "overview": OVERVIEW}


def test_the_strongest_findings_first_up_to_four() -> None:
    found = findings(ALL)
    assert [f.title for f in found] == [
        "Time trouble costs you", "Long thinks go wrong", "The middlegame is where you slip",
        "You let winning positions go",
    ]  # fmt: skip
    assert found[0].text.startswith("You score **29 %** in games where your clock runs low")
    assert found[1].segment == ("think_time", "30s_plus", "blunder")
    # The endgame's 20 per 100 has too few moves (100) to count: middlegame vs opening.
    assert "against 4.1 in the opening" in found[2].text


def test_openings_and_colours_when_there_is_room() -> None:
    found = findings({"openings": OPENINGS, "overview": OVERVIEW})
    assert [f.title for f in found] == ["Your best and worst openings"]  # colours: 3 points
    assert "**Van t Kruijs Opening** as Black: 63 %" in found[0].text
    assert "Tiny Gambit" not in found[0].text  # 5 games: too few
    lopsided = {"by_color": {"white": record(100, "60.0"), "black": record(100, "45.0")}}
    (colour,) = findings({"overview": lopsided})
    assert colour.title == "Stronger as White"


TROUBLE = "Time trouble costs you"


@pytest.mark.parametrize(
    ("views", "silent"),
    [
        ({}, None),  # nothing loaded: no findings at all
        ({"time": {**TIME, "games": [{"clock": "enough_time", **record(2000, "52.0")},
                                     {"clock": "time_trouble", **record(5, "0.0")}]}}, TROUBLE),
        ({"time": {**TIME, "games": [{"clock": "enough_time", **record(2000, "52.0")},
                                     {"clock": "time_trouble", **record(300, "48.0")}]}}, TROUBLE),
        ({"weaknesses": {"by_phase": [bucket("phase", "opening", 5000, "5.0"),
                                      bucket("phase", "middlegame", 5000, "5.5")],
                         "by_position": []}}, "The middlegame is where you slip"),
    ],
    ids=["no data", "too few games", "small gap", "phases alike"],
)  # fmt: skip
def test_weak_evidence_stays_silent(views, silent) -> None:
    titles = [f.title for f in findings(views)]
    if silent is None:
        assert titles == []
    else:
        assert silent not in titles


# ---------------------------------------------------- opening a finding's list ---


class Api:
    def stats(self, username, view, params):
        return {"total": 0, "moves": []}


def list_script() -> None:
    from dashboard import move_list

    move_list.render(None, "think_time", bucket_names={"30s_plus": "30 s +"})


def test_a_finding_opens_its_move_list_without_a_click(monkeypatch) -> None:
    monkeypatch.setattr(session, "client", lambda: Api())
    st.cache_data.clear()
    app = AppTest.from_function(list_script, default_timeout=30)
    app.session_state["username"] = "me"
    app.session_state[move_list.PRESELECTED] = ("think_time", "30s_plus", "blunder")
    app.run()
    assert app.markdown[0].value == "**Blunder · 30 s +**: 0 moves"

    other = AppTest.from_function(list_script, default_timeout=30)  # another chart's segment
    other.session_state["username"] = "me"
    other.session_state[move_list.PRESELECTED] = ("phase", "middlegame", "blunder")
    other.run()
    assert len(other.markdown) == 0
    assert insights.MAX_FINDINGS == 4
