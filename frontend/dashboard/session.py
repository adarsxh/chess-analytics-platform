"""State shared by every page: the API client, the selected player and the filters.

Streamlit re-runs the whole script on every interaction; `st.session_state` keeps values
between runs, `st.cache_resource` keeps one API client, `st.cache_data` caches responses.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

import streamlit as st

from dashboard.api import DEFAULT_PLATFORM, ApiClient, filter_params

CACHE_SECONDS = 60  # stats change only after a sync or an analysis
# Platforms the sidebar offers, with their display names (ADR-038: separate accounts).
PLATFORMS = {"chesscom": "Chess.com", "lichess": "Lichess"}


@dataclass(frozen=True)
class Selection:
    username: str
    time_class: str | None
    since: date | None
    until: date | None
    platform: str = DEFAULT_PLATFORM

    @property
    def params(self) -> dict[str, str]:
        return filter_params(self.time_class, self.since, self.until, self.platform)

    @property
    def platform_name(self) -> str:
        return PLATFORMS[self.platform]


def platform() -> str:
    """The platform chosen in the sidebar."""
    return st.session_state.get("platform") or DEFAULT_PLATFORM


def platform_name() -> str:
    return PLATFORMS[platform()]


def switch_platform() -> None:
    """Sidebar callback: each platform keeps its own username (separate accounts)."""
    usernames = st.session_state.setdefault("usernames", {})
    usernames[st.session_state.get("platform_shown", DEFAULT_PLATFORM)] = st.session_state.get(
        "username", ""
    )
    st.session_state["username"] = usernames.get(platform(), "")
    st.session_state["platform_shown"] = platform()


@st.cache_resource
def _shared_client() -> ApiClient:
    return ApiClient.from_env()


def client() -> ApiClient:
    """The API client, sending this browser session's sign-in token (ADR-039)."""
    return _shared_client().signed_in_as(st.session_state.get("token"))


def signed_in() -> bool:
    return bool(st.session_state.get("token"))


def start(signed: dict[str, Any], me: dict[str, Any]) -> None:
    """Remember a sign-in; fill each platform's username with the first linked account."""
    st.session_state["token"] = signed["token"]
    st.session_state["email"] = signed["email"]
    usernames: dict[str, str] = {}
    for player in me["players"]:
        usernames.setdefault(player["platform"], player["username"])
    st.session_state["usernames"] = usernames
    st.session_state["username"] = usernames.get(platform(), "")


def end() -> None:
    """Forget the sign-in and everything chosen with it."""
    for key in ("token", "email", "usernames", "username"):
        st.session_state.pop(key, None)


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def stats(username: str, view: str, params: tuple[tuple[str, str], ...]) -> Any:
    """Cached per player, view and filters (`params` is a tuple so it can be hashed)."""
    return client().stats(username, view, dict(params))


def selection() -> Selection | None:
    """The player and filters chosen in the sidebar; None until a player is entered."""
    username = st.session_state.get("username", "").strip()
    if not username:
        return None
    since, until = (list(st.session_state.get("dates") or ()) + [None, None])[:2]
    time_class = st.session_state.get("time_class")
    return Selection(
        username, None if time_class == "all" else time_class, since, until, platform()
    )
