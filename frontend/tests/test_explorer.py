"""The opening explorer on the Openings page (ADR-037), against a fake API."""

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from dashboard import explorer, session

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
AFTER_E4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"


def nxt(uci, san, games, score):
    return {"uci": uci, "san": san, "games": games, "wins": 1, "draws": 0, "losses": 1,
            "score_percent": score, "share_percent": "50.0"}  # fmt: skip


RESPONSES = {
    "": {"color": "white", "moves": [], "fen": START, "your_turn": True, "depth_limit": 30,
         "games": 12, "wins": 6, "draws": 0, "losses": 6, "score_percent": "50.0",
         "next": [nxt("e2e4", "e4", 10, "55.0"), nxt("d2d4", "d4", 2, "25.0")]},
    "e2e4": {"color": "white", "moves": [{"uci": "e2e4", "san": "e4"}], "fen": AFTER_E4,
             "your_turn": False, "depth_limit": 30, "games": 10, "wins": 5, "draws": 1,
             "losses": 4, "score_percent": "55.0", "next": [nxt("e7e5", "e5", 10, "55.0")]},
}  # fmt: skip


class Api:
    def __init__(self) -> None:
        self.asked: list[dict] = []

    def stats(self, username, view, params):
        self.asked.append(params)
        return RESPONSES[params["moves"]]


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Api:
    fake = Api()
    monkeypatch.setattr(session, "client", lambda: fake)
    st.cache_data.clear()
    return fake


def script() -> None:
    from dashboard import explorer

    explorer.render()


def page(**state) -> AppTest:
    app = AppTest.from_function(script, default_timeout=30)
    app.session_state["username"] = "me"
    for key, value in state.items():
        app.session_state[key] = value
    return app.run()


def test_the_start_position_lists_my_first_moves(api: Api) -> None:
    app = page()
    assert not app.exception
    assert app.markdown[0].value == "**Start position** · 12 games · your score 50 %"
    table = app.dataframe[0].value
    assert table["move"].tolist() == ["e4", "d4 ·"]  # d4: 2 games, too few to judge
    assert table["record"].tolist() == ["1 / 0 / 1", "1 / 0 / 1"]
    assert any(c.value.startswith("Your move: what you played here") for c in app.caption)
    assert len(app.get("image")) == 1
    assert api.asked[0]["color"] == "white" and api.asked[0]["moves"] == ""


def test_going_deeper_and_back(api: Api) -> None:
    app = page(**{explorer.line_key("white"): ["e2e4"]})
    assert app.markdown[0].value == "**1. e4** · 10 games · your score 55 %"
    assert any(c.value.startswith("Their move: what your opponents played") for c in app.caption)
    next(b for b in app.button if b.label == "◀ Back one move").click().run()
    assert app.markdown[0].value.startswith("**Start position**")
    assert next(b for b in app.button if b.label == "⟲ Start position").disabled


def test_line_text_and_next_frame() -> None:
    assert explorer.line_text([]) == "Start position"
    assert explorer.line_text([{"uci": "e2e4"}, {"uci": "e7e5"}, {"uci": "g1f3"}]) == (
        "1. e4 e5 2. Nf3"
    )
    frame = explorer.next_frame(RESPONSES[""]["next"])
    assert frame["uci"].tolist() == ["e2e4", "d2d4"] and frame["score"].tolist() == [55.0, 25.0]
