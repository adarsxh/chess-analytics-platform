"""Signing in, signing out and linking accounts, run by AppTest against a fake API."""

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from dashboard import session
from dashboard.api import Rejected, Unauthorized

APP = str(Path(__file__).resolve().parents[1] / "app.py")
EMPTY = {"total": {"games": 0, "wins": 0, "draws": 0, "losses": 0, "score_percent": None},
         "by_time_class": {}, "by_color": {}}  # fmt: skip


class FakeApi:
    def __init__(self) -> None:
        self.players = [{"player_id": 1, "platform": "lichess", "username": "me_on_lichess"}]
        self.calls: list[str] = []
        self.revoked: set[str] = set()

    def login(self, email, password):
        self.calls.append(f"login:{email}")
        if password != "right password":
            raise Unauthorized("wrong email or password")
        return {"token": "t0k3n", "email": email, "user_id": 1, "expires_at": "2027-01-01"}

    def register(self, email, password):
        self.calls.append(f"register:{email}")
        if email == "taken@example.test":
            raise Rejected("an account with this email already exists")
        return {"token": "t0k3n", "email": email, "user_id": 2, "expires_at": "2027-01-01"}

    def logout(self):
        self.calls.append("logout")

    def me(self):
        if st.session_state.get("token") in self.revoked:
            raise Unauthorized("sign in first")
        return {"user_id": 1, "email": "me@example.test", "players": list(self.players)}

    def link_player(self, platform, username):
        self.calls.append(f"link:{platform}:{username}")
        self.players.append({"player_id": 2, "platform": platform, "username": username})
        return {"player": self.players[-1], "sync_job_id": 9}

    def unlink_player(self, platform, username):
        self.calls.append(f"unlink:{platform}:{username}")
        self.players = [p for p in self.players if p["username"] != username]

    def stats(self, username, view, params):
        return EMPTY


@pytest.fixture
def cookies(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """The browser's cookies as the page sent them when it loaded."""
    jar: dict[str, str] = {}
    monkeypatch.setattr(session, "_browser_cookies", lambda: jar)
    return jar


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch, cookies: dict[str, str]) -> FakeApi:
    fake = FakeApi()
    monkeypatch.setattr(session, "client", lambda: fake)
    return fake


def cookie_scripts(app: AppTest) -> list[str]:
    return [e.proto.body for e in app.get("html") if "document.cookie" in e.proto.body]


def sign_in_form(app: AppTest, email: str, password: str, *, create: bool = False) -> AppTest:
    prefix = "create" if create else "sign_in"
    app.text_input(key=f"{prefix}:email").input(email)
    app.text_input(key=f"{prefix}:password").input(password)
    label = "Create account" if create else "Sign in"
    return next(b for b in app.button if b.label == label).click().run()


def test_only_the_sign_in_screen_until_signed_in(api: FakeApi) -> None:
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert [t.label for t in app.tabs] == ["Sign in", "Create account"]
    assert len(app.sidebar.text_input) == 0  # no player box, no pages


def test_wrong_password_says_so_and_stays_signed_out(api: FakeApi) -> None:
    app = sign_in_form(AppTest.from_file(APP, default_timeout=30).run(), "me@example.test", "nope")
    assert app.error[0].value == "Wrong email or password"
    assert "token" not in app.session_state


def test_signing_in_fills_the_linked_accounts(api: FakeApi) -> None:
    app = AppTest.from_file(APP, default_timeout=30).run()
    app = sign_in_form(app, "me@example.test", "right password")

    assert app.session_state["token"] == "t0k3n"
    assert app.session_state["usernames"] == {"lichess": "me_on_lichess"}
    assert "Signed in as me@example.test" in [c.value for c in app.sidebar.caption]

    app.sidebar.segmented_control(key="platform").set_value("lichess").run()
    assert app.sidebar.text_input(key="username").value == "me_on_lichess"


def test_taken_email_is_reported(api: FakeApi) -> None:
    app = AppTest.from_file(APP, default_timeout=30).run()
    app = sign_in_form(app, "taken@example.test", "a long password", create=True)
    assert "already exists" in app.error[0].value


def test_sign_out_returns_to_the_sign_in_screen(api: FakeApi) -> None:
    app = AppTest.from_file(APP, default_timeout=30)
    app.session_state["token"] = "t0k3n"
    app.session_state["email"] = "me@example.test"
    app.run()
    next(b for b in app.sidebar.button if b.label == "Sign out").click().run()

    assert api.calls == ["logout"]
    assert "token" not in app.session_state
    assert [t.label for t in app.tabs] == ["Sign in", "Create account"]


def accounts_script() -> None:
    from dashboard import accounts

    accounts.render()


def test_link_and_remove_accounts(api: FakeApi) -> None:
    app = AppTest.from_function(accounts_script, default_timeout=30).run()
    assert "**me_on_lichess** · Lichess" in [m.value for m in app.markdown]

    app.text_input(key="link:username").input("me_on_chesscom")
    app = next(b for b in app.button if b.label == "Link account").click().run()
    assert api.calls == ["link:chesscom:me_on_chesscom"]
    assert "**me_on_chesscom** · Chess.com" in [m.value for m in app.markdown]

    app.button(key="unlink:lichess:me_on_lichess").click().run()
    assert api.calls[-1] == "unlink:lichess:me_on_lichess"
    assert "**me_on_lichess** · Lichess" not in [m.value for m in app.markdown]


# --------------------------------------------- staying signed in (ADR-042) ---


def test_signing_in_saves_the_token_in_a_cookie(api: FakeApi) -> None:
    app = sign_in_form(AppTest.from_file(APP, default_timeout=30).run(), "me@example.test",
                       "right password")  # fmt: skip
    [script] = cookie_scripts(app)
    assert '"t0k3n"' in script and "Max-Age=2592000" in script and "SameSite=Strict" in script


def test_a_reload_with_the_cookie_stays_signed_in(api: FakeApi, cookies) -> None:
    cookies[session.COOKIE] = "t0k3n"
    app = AppTest.from_file(APP, default_timeout=30).run()  # a fresh browser session
    assert not app.exception
    assert not app.tabs  # no sign-in screen
    assert app.session_state["email"] == "me@example.test"
    assert app.session_state["usernames"] == {"lichess": "me_on_lichess"}
    assert not [c for c in api.calls if c.startswith("login")]


def test_an_expired_cookie_shows_the_sign_in_screen_and_is_deleted(api: FakeApi, cookies) -> None:
    cookies[session.COOKIE] = "old"
    api.revoked.add("old")
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert [t.label for t in app.tabs] == ["Sign in", "Create account"]
    [script] = cookie_scripts(app)
    assert "Max-Age=0" in script


def test_signing_out_deletes_the_cookie_and_stays_signed_out(api: FakeApi, cookies) -> None:
    cookies[session.COOKIE] = "t0k3n"  # what the page sent when it loaded
    app = AppTest.from_file(APP, default_timeout=30).run()
    next(b for b in app.sidebar.button if b.label == "Sign out").click().run()
    assert "logout" in api.calls
    assert [t.label for t in app.tabs] == ["Sign in", "Create account"]
    assert "Max-Age=0" in cookie_scripts(app)[0]

    app.run()  # the old cookie is still in this page's request: it must not sign back in
    assert [t.label for t in app.tabs] == ["Sign in", "Create account"]


def test_no_cookie_no_script(api: FakeApi) -> None:
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert cookie_scripts(app) == []
