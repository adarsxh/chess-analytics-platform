"""Signing in and the user's linked chess accounts (ADR-039).

The sign-in lasts for this browser tab: Streamlit keeps it in session state, so a page
reload signs out. The token never appears in a URL.
"""

import contextlib

import streamlit as st

from dashboard import session
from dashboard.api import ApiError, NotFound, Rejected, Unauthorized


def sign_in_screen() -> None:
    """Shown instead of the app until the user signs in."""
    st.title("♟ Chess Analytics")
    st.caption("Your games from Chess.com and Lichess, analysed with Stockfish.")
    sign_in, create = st.tabs(["Sign in", "Create account"])
    with sign_in, st.form("sign_in"):
        email = st.text_input("Email", key="sign_in:email")
        password = st.text_input("Password", type="password", key="sign_in:password")
        if st.form_submit_button("Sign in", type="primary"):
            _attempt(lambda: session.client().login(email, password))
    with create, st.form("create_account"):
        email = st.text_input("Email", key="create:email")
        password = st.text_input("Password", type="password", key="create:password",
                                 help="At least 10 characters")  # fmt: skip
        if st.form_submit_button("Create account", type="primary"):
            _attempt(lambda: session.client().register(email, password))


def _attempt(request) -> None:
    try:
        signed = request()
        st.session_state["token"] = signed["token"]  # the next request must carry it
        session.start(signed, session.client().me())
    except (Unauthorized, Rejected) as exc:
        session.end()
        st.error(str(exc).capitalize())
        return
    except ApiError as exc:
        session.end()
        st.error(f"The API returned an error: {exc}")
        return
    st.rerun()


def sign_out() -> None:
    with contextlib.suppress(ApiError):  # an expired session is signed out already
        session.client().logout()
    session.end()


def render() -> None:
    """The "My accounts" page: link and unlink Chess.com and Lichess accounts."""
    st.header("My accounts")
    st.caption(
        "Link your accounts on each platform; each is synced as soon as it's linked. "
        "Linking doesn't check that an account is yours; anyone's games are public."
    )
    try:
        players = session.client().me()["players"]
    except ApiError as exc:
        st.error(f"The API returned an error: {exc}")
        return

    session.remember_linked(players)
    for player in players:
        name, platform = player["username"], player["platform"]
        left, right = st.columns([4, 1], vertical_alignment="center")
        left.markdown(f"**{name}** · {session.PLATFORMS[platform]}")
        if right.button("Remove", key=f"unlink:{platform}:{name}"):
            with contextlib.suppress(NotFound):  # removed already, e.g. in another tab
                session.client().unlink_player(platform, name)
            st.rerun()
    if not players:
        st.info("No accounts linked yet.")

    with st.form("link", clear_on_submit=True):
        platform = st.segmented_control("Platform", list(session.PLATFORMS),
                                        format_func=session.PLATFORMS.get, default="chesscom",
                                        required=True, key="link:platform")  # fmt: skip
        username = st.text_input("Username", key="link:username")
        if st.form_submit_button("Link account", type="primary") and username.strip():
            try:
                session.client().link_player(platform, username.strip())
            except Rejected as exc:
                st.error(str(exc).capitalize())
                return
            except ApiError as exc:
                st.error(f"The API returned an error: {exc}")
                return
            usernames = st.session_state.setdefault("usernames", {})
            usernames.setdefault(platform, username.strip())
            st.rerun()
