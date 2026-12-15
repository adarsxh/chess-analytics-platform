"""Signing in, signing out and linking accounts, run by AppTest against a fake API."""

from pathlib import Path

import pytest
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
def api(monkeypatch: pytest.MonkeyPatch) -> FakeApi:
    fake = FakeApi()
    monkeypatch.setattr(session, "client", lambda: fake)
    return fake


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
