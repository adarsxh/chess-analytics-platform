"""Phase 15: the move list under the charts and the study board on the game page."""

import chess
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from dashboard import session, study
from dashboard.move_list import selected_segment
from dashboard.tables import move_list_frame

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
UCIS = ["e2e4", "e7e5", "d1h5", "b8c6", "f1c4"]  # 1.e4 e5 2.Qh5 Nc6 3.Bc4
SIDE = {"rating_after": 750, "outcome": "win", "result_code": "win", "accuracy": None}
GAME = {
    "game_id": 7, "url": "https://www.chess.com/game/live/7", "time_class": "blitz",
    "time_control": "180+2", "end_time": "2026-11-01T10:00:00Z", "result": "white_win",
    "termination": "white won on time", "opening_name": "Scotch Game", "initial_fen": START,
    "white": {**SIDE, "username": "me"}, "black": {**SIDE, "username": "them"},
    # clock after each move and time spent; 3|2, so each move also earns 2 s
    "moves": [{"ply": i, "uci": u, "clock_ms": 170_000 - i * 1000, "time_spent_ms": 4_000}
              for i, u in enumerate(UCIS, start=1)],
}  # fmt: skip
ANALYSIS = {
    "status": "succeeded", "fresh": True, "error": None, "classifier_version": 2,
    "engine": {"name": "stockfish", "version": "19", "nodes_per_position": 600000},
    "accuracy": {"white": "80.0", "black": "60.0"},
    "positions": [
        {"ply": 0, "score_cp": 20, "mate_in": None, "best_move_uci": "e2e4",
         "pv_uci": ["e2e4", "e7e5"]},
        {"ply": 1, "score_cp": 30, "mate_in": None, "best_move_uci": "e7e5", "pv_uci": []},
        {"ply": 2, "score_cp": 25, "mate_in": None, "best_move_uci": "g1f3",
         "pv_uci": ["g1f3", "b8c6", "f1b5"]},
        {"ply": 3, "score_cp": -10, "mate_in": None, "best_move_uci": "b8c6",
         "pv_uci": ["b8c6"]},
        {"ply": 4, "score_cp": 0, "mate_in": 2, "best_move_uci": "h5f7", "pv_uci": []},
        {"ply": 5, "score_cp": None, "mate_in": -1, "best_move_uci": None, "pv_uci": []},
    ],
    "moves": [{"ply": 1, "color": "white", "san": "e4", "uci": "e2e4", "label": "best",
               "win_loss": "0.00"},
              {"ply": 3, "color": "white", "san": "Qh5", "uci": "d1h5", "label": "inaccuracy",
               "win_loss": "12.50"}],
}  # fmt: skip


# ------------------------------------------------------------ study position ---


def test_the_position_before_the_move_with_what_was_played() -> None:
    position = study.study_position(GAME, ANALYSIS, 3)  # before 2.Qh5

    assert position.board.fen().startswith("rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w")
    assert (position.mover, position.move_number, position.san) == ("White", "2.", "Qh5")
    assert (position.label, position.win_loss) == ("inaccuracy", 12.5)
    # 167 s left after it, 4 s spent, 2 s earned: 169 s when the player started thinking.
    assert (position.time_spent_ms, position.clock_before_ms) == (4_000, 169_000)
    assert position.best.uci() == "g1f3" and position.best_line_san == "2. Nf3 Nc6 3. Bb5"
    assert study.evaluation(position) == "+0.25"


def test_black_to_move_is_seen_from_blacks_side() -> None:
    position = study.study_position(GAME, ANALYSIS, 4)  # before 2...Nc6
    assert (position.mover, position.move_number) == ("Black", "2...")
    assert study.evaluation(position) == "+0.10"  # -10 for White is +0.10 for Black
    mate = study.study_position(GAME, ANALYSIS, 5)  # White mates in 2
    assert study.evaluation(mate) == "mate in 2"
    assert study.study_position(GAME, ANALYSIS, 4).label is None  # not every move labelled


def test_the_best_move_arrow_appears_only_when_shown() -> None:
    position = study.study_position(GAME, ANALYSIS, 3)
    hidden = study.board_svg(position, show_best=False)
    shown = study.board_svg(position, show_best=True)
    # python-chess draws an arrow as two shapes (shaft and head), both class "arrow".
    assert hidden.count('class="arrow"') == 2 and shown.count('class="arrow"') == 4
    assert study.BEST_COLOR in shown and study.BEST_COLOR not in hidden
    found = study.study_position(GAME, ANALYSIS, 1)  # e4 was the best move: one arrow
    assert study.board_svg(found, show_best=True).count('class="arrow"') == 2
    # Drawn from the mover's side: Black's here, so a1 is in the top-right corner.
    black = study.board_svg(study.study_position(GAME, ANALYSIS, 4), show_best=False)
    white = study.board_svg(study.study_position(GAME, ANALYSIS, 3), show_best=False)
    (bx, by), (wx, wy) = square_xy(black, "a1"), square_xy(white, "a1")
    assert bx > wx and by < wy  # Black's side: a1 top-right; White's side: bottom-left


def square_xy(svg: str, square: str) -> tuple[int, int]:
    """Where python-chess drew a square: its x and y in the SVG."""
    import re

    match = re.search(rf'<rect[^>]*class="square [a-z]+ {square}"[^>]*>', svg)
    assert match, square
    x = re.search(r'x="([0-9.]+)"', match[0])[1]
    y = re.search(r'y="([0-9.]+)"', match[0])[1]
    return round(float(x)), round(float(y))


@pytest.mark.parametrize(("control", "ms"), [("180+2", 2000), ("600", 0), ("1/86400", None)])
def test_increment(control: str, ms: int | None) -> None:
    assert study._increment_ms({"time_control": control}) == ms


# ---------------------------------------------------------------- game page ---


class FakeApi:
    def __init__(self) -> None:
        self.explained: list[tuple[int, int]] = []

    def game(self, game_id):
        return GAME

    def analysis(self, game_id):
        return ANALYSIS

    def explanation(self, game_id, ply):
        self.explained.append((game_id, ply))
        return {"game_id": game_id, "ply": ply, "label": "inaccuracy",
                "headline": "Qh5 gets the queen out too early.",
                "details": ["Your win chance: 52 % before, 40 % after.",
                            "The engine's move was Nf3."],
                "motifs": []}  # fmt: skip


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> FakeApi:
    fake = FakeApi()
    monkeypatch.setattr(session, "client", lambda: fake)
    st.cache_data.clear()
    return fake


def game_script() -> None:
    from dashboard import game_page

    game_page.render()


def test_the_game_page_opens_at_the_move_and_hides_the_answer(api: FakeApi) -> None:
    app = AppTest.from_function(game_script, default_timeout=30)
    app.session_state["open_game"] = 7
    app.session_state["study_ply"] = 3
    app.run()

    assert not app.exception
    assert app.subheader[0].value == "Study: move 2. · White to play"
    assert len(app.get("image")) == 1  # the board
    text = " ".join(m.value for m in app.markdown)
    assert "Played **Qh5?!** (inaccuracy) · 12.5 % win chance lost" in text
    assert "Best:" not in text and "Thought for 4.0 s, with 2:49 on the clock." in text
    assert api.explained == [] and len(app.warning) == 0  # the explanation gives it away

    next(b for b in app.button if b.label == "Show best move").click().run()
    assert api.explained == [(7, 3)]
    assert app.warning[0].value == "**Qh5 gets the queen out too early.**"
    shown = [m.value for m in app.markdown]
    assert "- Your win chance: 52 % before, 40 % after." in shown
    assert not any("The engine's move was" in m for m in shown)  # "Best: Nf3" says it
    text = " ".join(m.value for m in app.markdown)
    assert "Best: **Nf3** · evaluation +0.25" in text
    assert any("Engine line: 2. Nf3 Nc6 3. Bb5" in c.value for c in app.caption)

    next(b for b in app.button if b.label == "Next move ⏭").click().run()
    assert app.query_params["ply"] == "4"
    assert app.subheader[0].value == "Study: move 2... · Black to play"
    assert "Best:" not in " ".join(m.value for m in app.markdown)  # hidden again: new move

    next(b for b in app.button if b.label == "Close the study board").click().run()
    assert "ply" not in app.query_params
    assert not app.subheader[0].value.startswith("Study")


def test_back_and_next_step_through_my_moves_only(api: FakeApi) -> None:
    app = AppTest.from_function(game_script, default_timeout=30)
    app.session_state["open_game"] = 7
    app.session_state["study_ply"] = 3
    app.session_state["username"] = "me"  # White
    app.run()

    next(b for b in app.button if b.label == "My next move ⏭").click().run()
    assert app.query_params["ply"] == "5"  # 3.Bc4: Black's 2...Nc6 skipped
    assert next(b for b in app.button if b.label == "My next move ⏭").disabled  # my last move
    next(b for b in app.button if b.label == "⏮ My previous move").click().run()
    assert app.query_params["ply"] == "3"


def test_the_board_says_which_side_is_mine_and_keeps_it_at_the_bottom(api: FakeApi) -> None:
    app = AppTest.from_function(game_script, default_timeout=30)
    app.session_state["open_game"] = 7
    app.session_state["study_ply"] = 3
    app.session_state["username"] = "me"  # White
    app.run()

    assert app.subheader[0].value == "Study: move 2. · your move (White)"
    shown = [m.value for m in app.markdown]
    assert "You are playing **White** ⚪" in shown
    assert shown[:2] == ["⚫ Black · **them** (750)",
                         "⚪ White · **me** (750) · you · to move"]  # top, bottom  # fmt: skip

    # With the opponent's moves shown, their move keeps my side at the bottom.
    app.toggle[0].set_value(True).run()
    next(b for b in app.button if b.label == "Next move ⏭").click().run()
    assert app.subheader[0].value == "Study: move 2... · opponent's move (Black)"
    shown = [m.value for m in app.markdown]
    assert shown[:2] == ["⚫ Black · **them** (750) · to move", "⚪ White · **me** (750) · you"]


def test_without_knowing_me_the_side_to_move_is_at_the_bottom() -> None:
    position = study.study_position(GAME, ANALYSIS, 4)  # Black to move
    mine = study.board_svg(position, show_best=False, bottom="white")
    default = study.board_svg(position, show_best=False)
    (_, wy), (_, dy) = square_xy(mine, "a1"), square_xy(default, "a1")
    assert wy > dy  # White at the bottom: a1 low; Black at the bottom (default): a1 high
    strip = study.player_strip(GAME, "black", None, to_move=True)
    assert strip == "⚫ Black · **them** (750) · to move"


def test_stepped_plies() -> None:
    assert study.stepped_plies(GAME, ("white",)) == [1, 3, 5]
    assert study.stepped_plies(GAME, ("black",)) == [2, 4]
    assert study.stepped_plies(GAME, ("white", "black")) == [1, 2, 3, 4, 5]
    black_starts = {**GAME, "initial_fen": START.replace(" w ", " b ")}
    assert study.stepped_plies(black_starts, ("black",)) == [1, 3, 5]


def test_a_ply_outside_the_game_shows_the_plain_game(api: FakeApi) -> None:
    app = AppTest.from_function(game_script, default_timeout=30)
    app.session_state["open_game"] = 7
    app.session_state["study_ply"] = 99
    app.run()
    assert not app.exception
    assert not any(s.value.startswith("Study") for s in app.subheader)


# ---------------------------------------------------------------- move list ---


MOVES = {
    "total": 2,
    "moves": [
        {"game_id": 7, "end_time": "2026-11-01T10:00:00Z", "time_class": "blitz",
         "color": "white", "ply": 3, "move_number": 2, "san": "Qh5", "uci": "d1h5",
         "label": "blunder", "win_loss": "35.0", "time_spent_ms": 41_500,
         "clock_before_ms": 59_000, "best_move_uci": "g1f3", "opponent": "them",
         "opponent_rating": 760},
        {"game_id": 6, "end_time": "2026-10-30T10:00:00Z", "time_class": "daily",
         "color": "black", "ply": 10, "move_number": 5, "san": "Bxf7", "uci": "c4f7",
         "label": "blunder", "win_loss": "40.0", "time_spent_ms": None,
         "clock_before_ms": None, "best_move_uci": None, "opponent": "x",
         "opponent_rating": None},
    ],
}  # fmt: skip


def test_the_clicked_segment_is_read_from_the_chart_event() -> None:
    event = {"selection": {"segment": [{"bucket_id": "30s_plus", "label_id": "blunder"}]}}
    assert selected_segment(event) == ("30s_plus", "blunder")
    assert selected_segment({"selection": {"segment": []}}) is None
    assert selected_segment(None) is None


def test_move_list_rows() -> None:
    frame = move_list_frame(MOVES["moves"])
    assert frame["move"].tolist() == ["2. Qh5", "5... Bxf7"]
    assert frame["opponent"].tolist() == ["them (760)", "x (?)"]
    assert frame["thought_s"].tolist()[0] == 41.5
    assert frame["clock"].tolist()[0] == "0:59" and frame["clock"].isna().tolist()[1]
    assert frame[["game_id", "ply"]].values.tolist() == [[7, 3], [6, 10]]


class ListApi:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def stats(self, username, view, params):
        self.calls.append({"view": view, **params})
        return MOVES


def list_script() -> None:
    from dashboard import move_list

    event = {"selection": {"segment": [{"bucket_id": "30s_plus", "label_id": "blunder"}]}}
    move_list.render(event, "think_time", bucket_names={"30s_plus": "30 s +"})


def test_a_clicked_segment_lists_its_moves(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = ListApi()
    monkeypatch.setattr(session, "client", lambda: fake)
    st.cache_data.clear()
    app = AppTest.from_function(list_script, default_timeout=30)
    app.session_state["username"] = "me"
    app.session_state["time_class"] = "blitz"
    app.run()

    assert not app.exception
    assert app.markdown[0].value == "**Blunder · 30 s +**: 2 moves"
    assert app.dataframe[0].value["move"].tolist() == ["2. Qh5", "5... Bxf7"]
    assert fake.calls == [{"view": "moves", "dimension": "think_time", "bucket": "30s_plus",
                           "label": "blunder", "limit": "50", "time_class": "blitz",
                           "platform": "chesscom"}]  # fmt: skip


# ------------------------------------------------------------ replay, lines ---


def test_views_of_the_game_and_of_the_engine_lines() -> None:
    board, last = study.view_board(GAME, ANALYSIS, 3, ("game", 4))  # after 2...Nc6
    assert board.fen().startswith("r1bqkbnr/pppp1ppp/2n5/4p2Q/4P3/8/PPPP1PPP/RNB1KBNR w")
    assert last.uci() == "b8c6"
    assert study.view_board(GAME, ANALYSIS, 3, ("game", 0)) == (chess.Board(START), None)
    # Best line before 2.Qh5: 2.Nf3 Nc6 3.Bb5; two moves in, after 2...Nc6.
    board, last = study.view_board(GAME, ANALYSIS, 3, ("best", 2))
    assert last.uci() == "b8c6" and board.piece_at(chess.F3) == chess.Piece.from_symbol("N")
    # Their answer after 2.Qh5: step 0 is the position right after it.
    board, last = study.view_board(GAME, ANALYSIS, 3, ("reply", 0))
    assert last.uci() == "d1h5" and board.turn == chess.BLACK
    assert [study.view_limit(GAME, ANALYSIS, 3, m) for m in ("game", "best", "reply")] == [5, 3, 1]


def test_moves_strip_marks_the_current_and_the_studied_move() -> None:
    strip = study.moves_strip(GAME, 4, 3)
    assert strip == "1. e4 e5 2. Qh5 ✱ **Nc6** 3. Bc4"
    assert study.moves_strip(GAME, 0, 3).startswith("1. e4")  # the start: nothing in bold
    long_game = {**GAME, "moves": GAME["moves"] * 1}  # 5 plies: no ellipsis needed
    assert "…" not in study.moves_strip(long_game, 3, 3)


def test_evaluation_from_my_side() -> None:
    assert study.evaluation_at(ANALYSIS, 2, "white") == "+0.25 for you"
    assert study.evaluation_at(ANALYSIS, 2, "black") == "-0.25 for you"
    assert study.evaluation_at(ANALYSIS, 2, None) == "+0.25 (White's view)"
    assert study.evaluation_at(ANALYSIS, 4, "white") == "mate in 2 for you"
    assert study.evaluation_at(ANALYSIS, 99, "white") is None


def study_page(username: str | None = "me") -> AppTest:
    app = AppTest.from_function(game_script, default_timeout=30)
    app.session_state["open_game"] = 7
    app.session_state["study_ply"] = 3
    if username:
        app.session_state["username"] = username
    return app.run()


def click(app: AppTest, label: str) -> AppTest:
    return next(b for b in app.button if b.label == label).click().run()


def test_prev_and_next_replay_the_game_one_move_at_a_time(api: FakeApi) -> None:
    app = study_page()
    captions = [c.value for c in app.caption]
    assert "1. e4 **e5** 2. Qh5 ✱ Nc6 3. Bc4" in captions
    assert not any(c.startswith("Evaluation here") for c in captions)  # hidden: the answer

    click(app, "Next ▶")  # after 2.Qh5: the opponent's turn, both sides stepped
    captions = [c.value for c in app.caption]
    assert "1. e4 e5 **2. Qh5 ✱** Nc6 3. Bc4" in captions
    assert "Evaluation here: -0.10 for you" in captions
    assert app.query_params["ply"] == "3"  # still studying the same move
    click(app, "Next ▶")
    click(app, "◀ Prev")
    click(app, "◀ Prev")
    click(app, "◀ Prev")  # one before the studied move's position: after 1.e4
    assert "**1. e4**" in " ".join(c.value for c in app.caption)
    click(app, "↩ Back to the move")
    assert "1. e4 **e5** 2. Qh5 ✱ Nc6 3. Bc4" in [c.value for c in app.caption]


def test_the_engine_lines_step_by_step_once_the_answer_is_shown(api: FakeApi) -> None:
    app = study_page()
    assert not any(b.label == "▶ Play the best line" for b in app.button)  # answer hidden
    click(app, "Show best move")
    click(app, "▶ Play the best line")
    assert "The engine's best line, move 1 of 3: 2. Nf3" in [c.value for c in app.caption]
    click(app, "Next ▶")
    click(app, "Next ▶")
    assert "The engine's best line, move 3 of 3: 2. Nf3 Nc6 3. Bb5" in [
        c.value for c in app.caption
    ]
    assert next(b for b in app.button if b.label == "Next ▶").disabled  # end of the line
    click(app, "▶ Play their answer")  # Qh5 was an inaccuracy: what punishes it
    assert "Their best answer, move 0 of 1: start" in [c.value for c in app.caption]
    click(app, "Hide best move")  # hiding the answer also leaves the lines
    assert "1. e4 **e5** 2. Qh5 ✱ Nc6 3. Bc4" in [c.value for c in app.caption]
