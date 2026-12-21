"""State shared by every page: the API client, the selected player and the filters.

Streamlit re-runs the whole script on every interaction; `st.session_state` keeps values
between runs, `st.cache_resource` keeps one API client, `st.cache_data` caches responses.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

import streamlit as st

from dashboard.api import DEFAULT_PLATFORM, ApiClient, ApiError, Unauthorized, filter_params

CACHE_SECONDS = 60  # stats change only after a sync or an analysis
# Platforms the sidebar offers, with their display names (ADR-038: separate accounts).
PLATFORMS = {"chesscom": "Chess.com", "lichess": "Lichess"}
# "All": every linked account together (ADR-040); ratings still per platform.
ALL = "all"
CHOICES = {ALL: "All", **PLATFORMS}
ALL_NAME = "Chess.com / Lichess"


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
        return PLATFORMS.get(self.platform, ALL_NAME)

    @property
    def combined(self) -> bool:
        """All the user's linked accounts together, not one player."""
        return self.platform == ALL

    def is_me(self, platform: str, username: str) -> bool:
        """Is this side of a game the selected player (or, combined, any linked account)?"""
        if self.combined:
            return (platform, username.lower()) in linked()
        return platform == self.platform and username.lower() == self.username.lower()


def platform() -> str:
    """The platform chosen in the sidebar."""
    return st.session_state.get("platform") or DEFAULT_PLATFORM


def platform_name() -> str:
    return PLATFORMS.get(platform(), ALL_NAME)


def linked() -> set[tuple[str, str]]:
    """The signed-in user's linked accounts: (platform, lower-case username)."""
    return {(p, u.lower()) for p, u in st.session_state.get("linked", [])}


def remember_linked(players: list[dict[str, Any]]) -> None:
    st.session_state["linked"] = [(p["platform"], p["username"]) for p in players]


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
    st.session_state.pop("signed_out", None)
    st.session_state["token"] = signed["token"]
    st.session_state["email"] = signed["email"]
    usernames: dict[str, str] = {}
    for player in me["players"]:
        usernames.setdefault(player["platform"], player["username"])
    st.session_state["usernames"] = usernames
    st.session_state["username"] = usernames.get(platform(), "")
    remember_linked(me["players"])


def end() -> None:
    """Forget the sign-in and everything chosen with it, in this tab and (through the
    cookie, see sync_cookie) in the browser."""
    for key in ("token", "email", "usernames", "username", "linked"):
        st.session_state.pop(key, None)
    st.session_state["signed_out"] = True  # don't sign back in from the old cookie


# ----------------------------------------------- staying signed in (ADR-042) ---
# The session token also lives in a cookie, so a reload or a new tab stays signed in.
# Streamlit can read the browser's cookies (st.context.cookies, as sent when the page
# loaded) but not set them: a small script does that. The API stays the judge: an
# expired or revoked token in the cookie just shows the sign-in screen.
COOKIE = "chess_session"
COOKIE_MAX_AGE = 30 * 24 * 3600  # as long as the API's session (CHESS_SESSION_DAYS)


def _browser_cookies() -> Mapping[str, str]:
    return st.context.cookies


def restore() -> None:
    """Sign back in with the cookie's token after a reload (once per browser session)."""
    if signed_in() or st.session_state.get("signed_out"):
        return
    token = _browser_cookies().get(COOKIE)
    if not token:
        return
    st.session_state["token"] = token
    try:
        me = client().me()
    except Unauthorized:  # expired or signed out elsewhere: forget it
        end()
        return
    except ApiError:  # API unreachable: sign in by hand (the screen shows the error)
        st.session_state.pop("token", None)
        return
    start({"token": token, "email": me["email"]}, me)


def sync_cookie() -> None:
    """Make the browser's cookie match this session: set after signing in, deleted after
    signing out. Writes only when that changes."""
    token = st.session_state.get("token") or None
    if st.session_state.get("cookie_written", "unknown") == token:
        return
    if token is None and not st.session_state.get("signed_out"):
        return  # never signed in here: leave the cookie alone (restore() decides)
    st.session_state["cookie_written"] = token
    value, max_age = (token, COOKIE_MAX_AGE) if token else ("", 0)
    st.html(
        "<script>document.cookie = "
        f"{json.dumps(COOKIE + '=')} + encodeURIComponent({json.dumps(value)}) + "
        f"'; Path=/; Max-Age={max_age}; SameSite=Strict' + "
        "(location.protocol === 'https:' ? '; Secure' : '');</script>",
        unsafe_allow_javascript=True,
    )


def stats(username: str, view: str, params: tuple[tuple[str, str], ...]) -> Any:
    """One stats view for the selection: one player, or (platform "all") every linked
    account. Cached per player (or user), view and filters."""
    query = dict(params)
    if query.pop("platform", None) == ALL:
        return _my_stats(st.session_state.get("token", ""), view, tuple(sorted(query.items())))
    return _player_stats(username, view, params)


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def _player_stats(username: str, view: str, params: tuple[tuple[str, str], ...]) -> Any:
    return client().stats(username, view, dict(params))


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def _my_stats(token: str, view: str, params: tuple[tuple[str, str], ...]) -> Any:
    """Keyed by the session token too: each user's combined stats are their own."""
    return client().my_stats(view, dict(params))


def selection() -> Selection | None:
    """The player and filters chosen in the sidebar; None until a player is entered.
    With "All", the player is every linked account (the name is only a label)."""
    username = "All my accounts" if platform() == ALL else st.session_state.get("username", "")
    username = username.strip()
    if not username:
        return None
    since, until = (list(st.session_state.get("dates") or ()) + [None, None])[:2]
    time_class = st.session_state.get("time_class")
    return Selection(
        username, None if time_class == "all" else time_class, since, until, platform()
    )
