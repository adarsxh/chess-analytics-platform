"""A tiny fake of the Lichess API for end-to-end tests (standard library only).

CI never calls the real Lichess, so the e2e stack points the worker here. It serves
synthetic data from lichess_fixture.json and behaves like the real API where our code
depends on it:
- GET /api/user/{username}       → the player's or an opponent's profile, or 404
- GET /api/games/user/{username} → the player's games as NDJSON, filtered by creation
  time with since/until (milliseconds, inclusive)
- PUT /_e2e/profile/{username}   → test-only: edit a profile (verification codes)

    python stub_lichess.py   # listens on 0.0.0.0:8080
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

FIXTURE = json.loads((Path(__file__).parent / "lichess_fixture.json").read_text())
PLAYER = FIXTURE["user"]["id"]
USERS = {PLAYER: FIXTURE["user"], **FIXTURE["opponent_profiles"]}
PROFILES = USERS
SEND_EXTRA = ("application/json",)


def merge(target: dict, changes: dict) -> None:
    """Apply a test's profile edit (nested dicts merge, so other fields stay)."""
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            merge(target[key], value)
        else:
            target[key] = value


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        url = urlparse(self.path)
        path = url.path.lower()
        if path == "/health":
            return self._send(200, b'{"status": "ok"}', "application/json")
        if path.removeprefix("/api/user/") in USERS:
            body = json.dumps(USERS[path.removeprefix("/api/user/")]).encode()
            return self._send(200, body, "application/json")
        if path == f"/api/games/user/{PLAYER}":
            query = parse_qs(url.query)
            since = int(query.get("since", ["0"])[0])
            until = int(query.get("until", [str(2**62)])[0])
            games = [g for g in FIXTURE["games"] if since <= g["createdAt"] <= until]
            body = "".join(json.dumps(g) + "\n" for g in games).encode()
            return self._send(200, body, "application/x-ndjson")
        return self._send(404, b'{"error": "Not found"}', "application/json")

    def do_PUT(self) -> None:
        """Test-only: edit a stub profile, as a user would on the site (ADR-054 verification)."""
        username = self.path.lower().removeprefix("/_e2e/profile/")
        profile = PROFILES.get(username)
        if not self.path.lower().startswith("/_e2e/profile/") or profile is None:
            return self._send(404, b"{}", *SEND_EXTRA)
        changes = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        merge(profile, changes)
        return self._send(204, b"", *SEND_EXTRA)

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print(f"stub Lichess API serving player {PLAYER!r} on :8080", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
