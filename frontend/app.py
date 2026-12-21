"""Dashboard entry point: `streamlit run app.py` (from the frontend/ directory).

The sidebar holds what every page shares (player, time class, dates); each page reads it
through dashboard.session and fetches what it needs from the API.
"""

import streamlit as st

from dashboard import accounts, jobs, navigation, session
from dashboard.tables import TIME_CLASSES

SYNC_JOB = "sync_job"

st.set_page_config(page_title="Chess Analytics", page_icon="♟", layout="wide")

# Keep the sidebar's choices across page switches: Streamlit forgets a widget's value when
# code switches pages (st.switch_page, e.g. from an Overview finding) unless it is set
# again on every run. The fields still show the old text, but pages would get nothing.
for _key in ("platform", "username", "time_class", "dates"):
    if _key in st.session_state:
        st.session_state[_key] = st.session_state[_key]

session.restore()  # ADR-042: a reload stays signed in (cookie)
session.sync_cookie()
if not session.signed_in():  # ADR-039: nothing but the sign-in screen until signed in
    accounts.sign_in_screen()
    st.stop()

with st.sidebar:
    st.title("♟ Chess Analytics")
    st.segmented_control(
        "Platform",
        list(session.CHOICES),
        format_func=session.CHOICES.get,
        default="chesscom",
        required=True,
        key="platform",
        on_change=session.switch_platform,
    )
    if session.platform() == session.ALL:
        st.caption("Every account linked under *My accounts*, together.")
    else:
        st.text_input(f"{session.platform_name()} username", key="username")
    st.selectbox("Time class", ["all", *TIME_CLASSES], key="time_class")
    st.date_input("Dates (optional)", value=(), key="dates", format="YYYY-MM-DD")

    selected = session.selection()
    jobs.show_result(SYNC_JOB, "Sync")
    if jobs.active(SYNC_JOB):
        jobs.follow(SYNC_JOB, "Sync")
    elif selected is not None and selected.combined:
        st.caption("Pick Chess.com or Lichess to sync it.")
    elif st.button(
        f"Sync from {session.platform_name()}",
        disabled=selected is None,
        width="stretch",
        help="Fetch new games; the 20 newest are then analysed in the background",
    ):
        jobs.start(
            SYNC_JOB,
            lambda: session.client().request_sync(selected.username, platform=selected.platform),
        )
        st.rerun()

    st.divider()
    st.caption(f"Signed in as {st.session_state.get('email', '')}")
    if st.button("Sign out", width="stretch"):
        accounts.sign_out()
        st.rerun()

st.navigation(navigation.SECTIONS, expanded=True).run()  # every section open
