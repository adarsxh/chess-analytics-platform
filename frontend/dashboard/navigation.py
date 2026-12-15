"""The app's pages, defined once so pages can link to each other (st.switch_page)."""

import streamlit as st

from dashboard import (
    accounts,
    accuracy_page,
    game_page,
    games_page,
    openings_page,
    opponents_page,
    overview_page,
    time_page,
)

# The default page is always served at "/", so it takes no url_path.
OVERVIEW = st.Page(overview_page.render, title="Overview", icon="📊", default=True)
OPENINGS = st.Page(openings_page.render, title="Openings", icon="📖", url_path="openings")
ACCURACY = st.Page(accuracy_page.render, title="Accuracy", icon="🎯", url_path="accuracy")
OPPONENTS = st.Page(opponents_page.render, title="Opponents", icon="🌍", url_path="opponents")
TIME = st.Page(time_page.render, title="Time", icon="⏱️", url_path="time")
GAMES = st.Page(games_page.render, title="Games", icon="📋", url_path="games")
GAME = st.Page(game_page.render, title="Game", icon="🔍", url_path="game")
ACCOUNTS = st.Page(accounts.render, title="My accounts", icon="👤", url_path="accounts")

# Sidebar sections: statistics over all (filtered) games, then single games.
SECTIONS = {"Statistics": [OVERVIEW, OPENINGS, ACCURACY, TIME, OPPONENTS],
            "Games": [GAMES, GAME], "Account": [ACCOUNTS]}  # fmt: skip
