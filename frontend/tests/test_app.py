"""The statistics pages (Overview, Openings, Accuracy, Time, Opponents), run by AppTest
against a fake API.

The Overview is the default page, so it runs through the real app.py (sidebar included);
the other pages run on their own via AppTest.from_function.
"""

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from dashboard import session
from dashboard.api import NotFound

APP = str(Path(__file__).resolve().parents[1] / "app.py")
# The good-move rates of a bucket (fake: the same everywhere); none for a bucket without moves.
GOOD = {
    "great_per_100": "0.0",
    "best_per_100": "30.0",
    "excellent_per_100": "30.0",
    "good_per_100": "26.0",
}
NO_GOOD = dict.fromkeys(GOOD)
RECORD = {"games": 2, "wins": 1, "draws": 0, "losses": 1, "score_percent": "50.0"}
STATS = {
    "overview": {"total": RECORD, "by_time_class": {"rapid": RECORD},
                 "by_color": {"white": RECORD}},
    "rating-history": [{"time_class": "rapid", "day": "2026-11-01", "rating": 750, "games": 2}],
    "openings": [{"opening": "Scotch Game", "color": "white", "eco": "C45", **RECORD}],
    "accuracy": {
        "coverage": {"analysed_games": 1, "total_games": 2, "percent": "50.0"},
        "summary": {"accuracy": "78.4", "inaccuracies_per_game": "2.00",
                    "mistakes_per_game": "0.00", "blunders_per_game": "1.00"},
        "games": [{"game_id": 9, "end_time": "2026-11-01T10:00:00Z", "time_class": "rapid",
                   "color": "white", "outcome": "win", "accuracy": "78.4",
                   "source_accuracy": "70.1", "moves": 30, "inaccuracies": 2,
                   "mistakes": 0, "blunders": 1}],
    },
    "accuracy-by-month": [
        {"month": "2026-10-01", "total_games": 3, "analysed_games": 0, "percent": "0.0",
         "accuracy": None, "inaccuracies_per_game": None, "mistakes_per_game": None,
         "blunders_per_game": None},
        {"month": "2026-11-01", "total_games": 2, "analysed_games": 1, "percent": "50.0",
         "accuracy": "78.4", "inaccuracies_per_game": "2.00", "mistakes_per_game": "0.00",
         "blunders_per_game": "1.00"},
    ],
    "weaknesses": {
        "by_phase": [
            {"phase": "opening", "moves": 10, "accuracy": "90.1", "great_per_100": "10.0",
             "best_per_100": "30.0",
             "excellent_per_100": "30.0", "good_per_100": "20.0", "inaccuracies_per_100": "10.0",
             "mistakes_per_100": "0.0", "blunders_per_100": "0.0"},
            {"phase": "middlegame", "moves": 15, "accuracy": "70.2", **GOOD,
             "inaccuracies_per_100": "6.7", "mistakes_per_100": "0.0", "blunders_per_100": "6.7"},
            {"phase": "endgame", "moves": 0, "accuracy": None, **NO_GOOD,
             "inaccuracies_per_100": None, "mistakes_per_100": None, "blunders_per_100": None},
        ],
        "by_position": [
            {"position": p, "moves": n, "accuracy": "80.0", **GOOD, "inaccuracies_per_100": "4.0",
             "mistakes_per_100": "0.0", "blunders_per_100": "4.0"}
            for p, n in (("winning", 5), ("equal", 15), ("losing", 5))
        ],
        "by_opponent": [
            {"band": b, "games": 1 if b == "similar" else 0, "wins": 1 if b == "similar" else 0,
             "draws": 0, "losses": 0, "score_percent": "100.0" if b == "similar" else None,
             "analysed_games": 1 if b == "similar" else 0,
             "accuracy": "78.4" if b == "similar" else None, "inaccuracies_per_game": None,
             "mistakes_per_game": None, "blunders_per_game": "1.00" if b == "similar" else None}
            for b in ("much_lower", "lower", "similar", "higher", "much_higher")
        ],
    },
    "explorer": {
        "color": "white", "moves": [],
        "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        "your_turn": True, "depth_limit": 30, "games": 2, "wins": 1, "draws": 0, "losses": 1,
        "score_percent": "50.0",
        "next": [{"uci": "e2e4", "san": "e4", "games": 2, "wins": 1, "draws": 0, "losses": 1,
                  "score_percent": "50.0", "share_percent": "100.0"}],
    },
    "countries": {
        "coverage": {"games": 40, "with_country": 30, "not_checked_yet": 6},
        "countries": [
            {"country_code": "IN", "country": "India", "games": 25, "wins": 15, "draws": 0,
             "losses": 10, "score_percent": "60.0", "analysed_games": 25, "accuracy": "70.1",
             "inaccuracies_per_game": "2.00", "mistakes_per_game": "1.00",
             "blunders_per_game": "1.50"},
            {"country_code": "XE", "country": "England", "games": 5, "wins": 1, "draws": 2,
             "losses": 2, "score_percent": "40.0", "analysed_games": 0, "accuracy": None,
             "inaccuracies_per_game": None, "mistakes_per_game": None,
             "blunders_per_game": None},
        ],
    },
    "time": {
        "coverage": {"analysed_games": 1, "total_games": 2, "percent": "50.0"},
        "by_clock": [
            {"clock": b, "moves": n, "accuracy": "80.0", **GOOD, "inaccuracies_per_100": "4.0",
             "mistakes_per_100": "0.0", "blunders_per_100": "4.0"}
            for b, n in (("enough_time", 25), ("time_trouble", 5))
        ],
        "by_think_time": [
            {"think_time": b, "moves": n, "accuracy": "80.0", **GOOD, "inaccuracies_per_100": "4.0",
             "mistakes_per_100": "0.0", "blunders_per_100": "4.0"}
            for b, n in (("under_2s", 10), ("2_to_5s", 10), ("5_to_15s", 10), ("15_to_30s", 0),
                         ("30s_plus", 0))
        ],
        "games": [
            {"clock": "enough_time", "games": 1, "wins": 1, "draws": 0, "losses": 0,
             "score_percent": "100.0"},
            {"clock": "time_trouble", "games": 1, "wins": 0, "draws": 0, "losses": 1,
             "score_percent": "0.0"},
        ],
    },
}  # fmt: skip


EMPTY = {"total": {**RECORD, "games": 0}, "by_time_class": {}, "by_color": {}}


IDLE = {"total_games": 2, "analysed_games": 1, "queued": 0, "running": 0, "expanding": False}
BUSY = {"total_games": 2, "analysed_games": 1, "queued": 1, "running": 0, "expanding": False}


class FakeApi:
    def __init__(self, known: set[str]) -> None:
        self.known, self.calls = known, []
        self.overview = STATS["overview"]
        self.progress, self.posted = IDLE, []
        self.stats_override: dict = {}

    def analysis_progress(self, username: str, platform: str = "chesscom") -> dict:
        return self.progress

    def request_analyse_all(self, username: str, platform: str = "chesscom") -> dict:
        self.posted.append(f"analyse_all:{username}")
        self.progress = BUSY
        return {"job_id": 1}

    def stop_analyse_all(self, username: str, platform: str = "chesscom") -> dict:
        self.posted.append(f"stop:{username}")
        self.progress = IDLE
        return {"cancelled": 1}

    def stats(self, username: str, view: str, params: dict) -> object:
        self.calls.append((username, view, params))
        if username not in self.known:
            raise NotFound(f"player {username!r} not found")
        if view == "overview":
            return self.overview
        return self.stats_override.get(view, STATS[view])

    def my_stats(self, view: str, params: dict) -> object:
        return self.stats("ALL", view, params)


@pytest.fixture
def fake_api(monkeypatch: pytest.MonkeyPatch) -> FakeApi:
    api = FakeApi(known={"me"})
    monkeypatch.setattr(session, "client", lambda: api)
    st.cache_data.clear()
    return api


def openings_script() -> None:
    from dashboard import openings_page

    openings_page.render()


def accuracy_script() -> None:
    from dashboard import accuracy_page

    accuracy_page.render()


def opponents_script() -> None:
    from dashboard import opponents_page

    opponents_page.render()


def time_script() -> None:
    from dashboard import time_page

    time_page.render()


def run(username: str = "", page=None, **state) -> AppTest:
    """The whole app (Overview) by default, or one page function on its own."""
    if page is None:
        app = AppTest.from_file(APP, default_timeout=30)
        app.session_state["token"] = "signed-in"  # past the sign-in screen
    else:
        app = AppTest.from_function(page, default_timeout=30)
    app.session_state["username"] = username
    for key, value in state.items():
        app.session_state[key] = value
    return app.run()


def views(api: FakeApi) -> set[str]:
    return {view for _, view, _ in api.calls}


ALL_PAGES = pytest.mark.parametrize(
    "page", [None, openings_script, accuracy_script, time_script, opponents_script],
    ids=["overview", "openings", "accuracy", "time", "opponents"],
)  # fmt: skip


@ALL_PAGES
def test_asks_for_a_username_first(fake_api: FakeApi, page) -> None:
    app = run(page=page)
    assert not app.exception
    assert "Link your Chess.com account" in app.info[0].value
    assert fake_api.calls == []


@ALL_PAGES
def test_an_unknown_player_gets_a_hint_not_a_crash(fake_api: FakeApi, page) -> None:
    app = run("ghost", page=page)
    assert not app.exception
    assert "hasn't been synced yet" in app.warning[0].value


@ALL_PAGES
def test_filters_are_sent_to_the_api(fake_api: FakeApi, page) -> None:
    run("me", page=page, time_class="rapid")
    assert fake_api.calls
    assert {params.get("time_class") for _, _, params in fake_api.calls} == {"rapid"}


@ALL_PAGES
def test_no_matching_games_says_so(fake_api: FakeApi, page) -> None:
    fake_api.overview = EMPTY
    app = run("me", page=page)
    assert not app.exception
    assert app.info[0].value == "No games match these filters."
    assert len(app.metric) == 0


def test_overview_shows_headline_results_and_rating(fake_api: FakeApi) -> None:
    app = run("me")
    assert not app.exception
    assert app.header[0].value == "Overview · me"
    metrics = {m.label: m.value for m in app.metric}
    assert metrics["Games"] == "2" and metrics["Accuracy"] == "78.4 %"
    assert app.caption[0].value == "1 win · 0 draws · 1 loss · accuracy from 1 analysed games"
    assert len(app.get("vega_lite_chart")) == 3  # results x2, rating history
    assert [s.value for s in app.subheader] == [
        "Results by time class", "Results by colour", "Rating history",
    ]  # fmt: skip
    assert views(fake_api) == {"overview", "rating-history", "accuracy", "weaknesses", "time",
                               "openings"}  # fmt: skip


def test_openings_page_shows_only_openings(fake_api: FakeApi) -> None:
    app = run("me", page=openings_script)
    assert not app.exception
    assert app.header[0].value == "Openings · me"
    assert [t.label for t in app.tabs] == ["As White", "As Black"]
    table, _explorer = app.dataframe  # the fake has openings as White only
    assert table.value["opening"].tolist() == ["Scotch Game"]
    assert views(fake_api) == {"overview", "openings", "explorer"}


def test_accuracy_page_shows_error_rates_and_games(fake_api: FakeApi) -> None:
    app = run("me", page=accuracy_script)
    assert not app.exception
    assert app.header[0].value == "Accuracy · me"
    assert {m.label: m.value for m in app.metric} == {
        "Accuracy": "78.4 %", "Inaccuracies / game": "2.00",
        "Mistakes / game": "0.00", "Blunders / game": "1.00",
    }  # fmt: skip
    assert app.caption[0].value == "From 1 of 2 games (50.0 %): analyse the rest below."
    assert len(app.get("vega_lite_chart")) == 5  # by month x2, by phase/position, per game
    assert [s.value for s in app.subheader] == [
        "Analyse older games", "By month", "Good moves and errors",
        "Accuracy per analysed game",
    ]  # fmt: skip
    opponents = app.dataframe[0].value
    assert opponents["band"].tolist() == [
        "25+ lower", "10–24 lower", "within ±9", "10–24 higher", "25+ higher",
    ]  # fmt: skip
    assert opponents["games"].tolist() == [0, 0, 1, 0, 0]
    assert views(fake_api) == {"overview", "accuracy", "accuracy-by-month", "weaknesses"}


def test_time_page_shows_time_trouble_and_errors_by_clock(fake_api: FakeApi) -> None:
    app = run("me", page=time_script)
    assert not app.exception
    assert app.header[0].value == "Time · me"
    assert {m.label: m.value for m in app.metric} == {
        "Games in time trouble": "1 (50%)", "Score in those games": "0.0 %",
        "Score in the others": "100.0 %",
    }  # fmt: skip
    assert [s.value for s in app.subheader] == ["Your moves and the clock"]
    assert len(app.get("vega_lite_chart")) == 2
    assert "5 of your 30 moves were made in time trouble" in app.caption[1].value
    assert views(fake_api) == {"overview", "time"}


def test_time_page_without_timed_or_analysed_games(fake_api: FakeApi) -> None:
    timed = STATS["time"]
    fake_api.stats_override = {"time": {**timed, "coverage": {**timed["coverage"],
                                                              "analysed_games": 0}}}  # fmt: skip
    app = run("me", page=time_script)
    assert "No analysed timed games yet." in [c.value for c in app.caption]
    assert len(app.get("vega_lite_chart")) == 0

    fake_api.stats_override = {"time": {**timed, "coverage": {
        "analysed_games": 0, "total_games": 0, "percent": None}}}  # fmt: skip
    st.cache_data.clear()  # responses are cached per view and filters
    app = run("me", page=time_script)
    assert app.info[0].value.startswith("No timed games match these filters")


def test_time_charts_use_readable_bucket_labels_in_order() -> None:
    from dashboard.stats import label_mix_chart
    from dashboard.tables import THINK_TIMES

    spec = label_mix_chart(STATS["time"]["by_think_time"], "think_time", list(THINK_TIMES),
                           "By time spent", labels=THINK_TIMES).to_dict()  # fmt: skip
    assert spec["encoding"]["y"]["sort"] == ["< 2 s", "2–5 s", "5–15 s", "15–30 s", "30 s +"]
    values = {row["think_time"] for row in spec["datasets"][spec["data"]["name"]]}
    assert values == set(THINK_TIMES.values())


def test_opponents_page_shows_countries_with_enough_games(fake_api: FakeApi) -> None:
    app = run("me", page=opponents_script)
    assert not app.exception
    assert app.header[0].value == "Opponents · me"
    assert "known for 30 of 40 games" in app.caption[0].value
    assert app.info[0].value.startswith("6 games' opponents haven't been looked up yet")
    assert len(app.get("vega_lite_chart")) == 1
    assert app.dataframe[0].value["country"].tolist() == ["🇮🇳 India"]  # England: 5 < 10
    assert views(fake_api) == {"overview", "countries"}

    app.select_slider[0].set_value(5).run()
    assert app.dataframe[0].value["country"].tolist() == ["🇮🇳 India", "🏳️ England"]

    app.select_slider[0].set_value(50).run()
    assert "No country has 50 games or more" in app.caption[-1].value


def test_opponents_page_before_any_profile_is_fetched(fake_api: FakeApi) -> None:
    fake_api.stats_override = {
        "countries": {
            "coverage": {"games": 40, "with_country": 0, "not_checked_yet": 40},
            "countries": [],
        }
    }
    app = run("me", page=opponents_script)
    assert not app.exception
    assert "known for 0 of 40 games" in app.caption[0].value
    assert len(app.dataframe) == 0 and len(app.get("vega_lite_chart")) == 0


def test_country_chart_has_a_reference_line_and_most_played_on_top() -> None:
    from dashboard.opponents_page import score_chart
    from dashboard.tables import countries_frame, flag

    assert (flag("IN"), flag("XE")) == ("🇮🇳", "🏳️")
    frame = countries_frame(STATS["countries"]["countries"], min_games=1)
    spec = score_chart(frame, overall=56.7).to_dict()
    bars, labels, rule = spec["layer"]
    assert bars["encoding"]["y"]["sort"] == ["🇮🇳 India", "🏳️ England"]
    assert bars["encoding"]["x"]["scale"]["domain"] == [0, 100]
    assert rule["mark"]["type"] == "rule" and rule["data"]["values"] == [{"overall": 56.7}]
    assert spec["height"] == {"step": 26}  # a fixed total height collapses in Streamlit


def test_analyse_all_starts_shows_progress_and_stops(fake_api: FakeApi) -> None:
    app = run("me", page=accuracy_script)
    progress = app.get("progress")[0].proto.text
    assert progress == "1 of 2 games analysed with the current engine settings (50%)"
    start = next(b for b in app.button if b.label.startswith("Analyse all"))
    assert start.label == "Analyse all 1 remaining games"

    start.click().run()

    assert fake_api.posted == ["analyse_all:me"]
    assert any("1 waiting · 0 being analysed now" in c.value for c in app.caption)
    stop = next(b for b in app.button if b.label == "Stop")

    stop.click().run()

    assert fake_api.posted == ["analyse_all:me", "stop:me"]
    assert app.success[0].value.startswith("Stopped: 1 games withdrawn")
    assert [b.label for b in app.button] == ["Analyse all 1 remaining games"]


def test_nothing_left_to_analyse(fake_api: FakeApi) -> None:
    fake_api.progress = {**IDLE, "analysed_games": 2}
    app = run("me", page=accuracy_script)
    assert "Every game is analysed with the current engine settings." in [
        c.value for c in app.caption
    ]
    assert len(app.button) == 0


def test_monthly_charts_show_months_with_analysed_games_only() -> None:
    from dashboard.accuracy_page import accuracy_by_month_chart, errors_by_month_chart
    from dashboard.tables import monthly_frame

    frame = monthly_frame(STATS["accuracy-by-month"])
    assert frame["month"].dt.strftime("%Y-%m").tolist() == ["2026-11"]  # October: none analysed

    accuracy = accuracy_by_month_chart(frame).to_dict()
    assert {layer["mark"]["type"] for layer in accuracy["layer"]} == {"line", "circle"}
    errors = errors_by_month_chart(frame).to_dict()
    assert errors["encoding"]["color"]["sort"] == ["inaccuracies", "mistakes", "blunders"]
    for spec in (accuracy["layer"][0], errors):  # month ticks only, labelled "Nov '26"
        axis = spec["encoding"]["x"]["axis"]
        assert axis["tickCount"] == {"interval": "month", "step": 1}
        assert axis["format"] == "%b '%y"
    assert accuracy["layer"][0]["encoding"]["y"]["scale"]["domain"] == [0, 100]


def test_label_mix_charts_keep_every_bucket_and_label_in_order() -> None:
    from dashboard.stats import LABEL_COLORS, label_mix_chart
    from dashboard.tables import PHASES, label_mix_frame

    rows = STATS["weaknesses"]["by_phase"]
    frame = label_mix_frame(rows, "phase")
    assert len(frame) == 21  # 3 phases x 7 labels, the empty endgame included as 0
    opening = frame[frame["phase"] == "opening"]
    assert opening["label"].tolist() == [
        "Great", "Best", "Excellent", "Good", "Inaccuracy", "Mistake", "Blunder",
    ]  # fmt: skip
    assert opening["per_100"].tolist() == [10, 30, 30, 20, 10, 0, 0]
    endgame = frame[frame["phase"] == "endgame"]
    assert set(endgame["per_100"]) == {0} and set(endgame["moves"]) == {0}

    spec = label_mix_chart(rows, "phase", PHASES, "By game phase").to_dict()
    assert spec["encoding"]["y"]["sort"] == ["opening", "middlegame", "endgame"]
    assert spec["encoding"]["x"]["scale"]["domain"] == [0, 100]
    color = spec["encoding"]["color"]
    assert color["sort"] == [
        "Great", "Best", "Excellent", "Good", "Inaccuracy", "Mistake", "Blunder",
    ]  # fmt: skip
    assert color["scale"]["range"] == list(LABEL_COLORS.values())  # best green … blunder red
    assert spec["encoding"]["order"]["field"] == "rank"  # stacked best first
    assert spec["height"] == {"step": 36}  # a fixed total height collapses in Streamlit


def test_sidebar_groups_statistics_and_games() -> None:
    from dashboard import navigation

    assert {section: [p.title for p in pages]
            for section, pages in navigation.SECTIONS.items()} == {
        "Statistics": ["Overview", "Openings", "Accuracy", "Time", "Opponents"],
        "Games": ["Games", "Game"],
        "Account": ["My accounts"],
    }  # fmt: skip


def test_rating_chart_labels_months_with_year_and_zooms_only_in_time() -> None:
    from dashboard.overview_page import rating_chart
    from dashboard.tables import rating_frame

    spec = rating_chart(rating_frame(STATS["rating-history"])).to_dict()

    label = spec["encoding"]["x"]["axis"]["labelExpr"]
    assert "date(datum.value) == 1" in label  # month starts: "Jul '25"; other ticks: "10 Nov"
    assert "%b '%y" in label and "%d %b" in label
    (zoom,) = spec["params"]
    assert zoom["bind"] == "scales" and zoom["select"]["encodings"] == ["x"]


def test_rating_axis_shows_whole_numbers_even_for_one_game() -> None:
    import pandas as pd

    from dashboard.overview_page import rating_chart

    one_game = pd.DataFrame(
        {
            "day": [pd.Timestamp("2026-12-11")],
            "time_class": ["rapid"],
            "rating": [1701],
            "games": [1],
        }
    )
    y = rating_chart(one_game).to_dict()["encoding"]["y"]
    assert y["axis"]["format"] == "d"
    assert y["scale"]["domain"] == [1651, 1751]

    spread = pd.concat([one_game, one_game.assign(rating=1900)], ignore_index=True)
    assert "domain" not in rating_chart(spread).to_dict()["encoding"]["y"]["scale"]


def test_all_my_accounts_uses_the_combined_stats(fake_api: FakeApi) -> None:
    fake_api.known.add("ALL")
    fake_api.stats_override["rating-history"] = [
        {"platform": "chesscom", "time_class": "rapid", "day": "2026-11-01", "rating": 750,
         "games": 5},
        {"platform": "lichess", "time_class": "rapid", "day": "2026-11-02", "rating": 1700,
         "games": 1},
    ]  # fmt: skip
    app = run(platform="all")

    assert not app.exception
    assert {username for username, _, _ in fake_api.calls} == {"ALL"}
    assert all("platform" not in params for _, _, params in fake_api.calls)
    assert app.header[0].value.endswith("All my accounts")
    # Two platforms: each rating is its own choice, never one mixed line.
    assert app.radio(key="rating_time_class").options == ["Chess.com rapid", "Lichess rapid"]


def test_combined_stats_are_cached_per_user(fake_api: FakeApi) -> None:
    fake_api.known.add("ALL")
    run(platform="all", token="user-1")
    calls = len(fake_api.calls)
    run(platform="all", token="user-2")  # another user: not served user-1's numbers
    assert len(fake_api.calls) > calls


def test_combined_accuracy_page_has_no_analyse_all(fake_api: FakeApi) -> None:
    fake_api.known.add("ALL")
    app = run(page=accuracy_script, platform="all")
    assert not app.exception
    assert "Analyse all" not in [b.label for b in app.button]
