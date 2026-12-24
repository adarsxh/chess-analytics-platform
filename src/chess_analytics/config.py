"""Application configuration, loaded from environment variables and an optional `.env` file.

Precedence (highest first): real environment variables > `.env` file > defaults below.
All variables use the `CHESS_` prefix, e.g. `CHESS_LOG_LEVEL=DEBUG`.

Settings are added here only when the component that needs them is built.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CHESS_",
        env_file=".env",
        env_file_encoding="utf-8",
        # .env is shared with docker compose (POSTGRES_* keys), so unknown keys must be
        # ignored. Trade-off: a typo like CHESS_LOG_LEVL is silently ignored too.
        # Invalid *values* for known settings still fail at startup.
        extra="ignore",
    )

    env: Literal["local", "test", "ci", "production"] = "local"
    log_level: LogLevel = "INFO"
    # Default to JSON: the safe choice for containers and production.
    # Developers opt into "console" via their local .env.
    log_format: Literal["console", "json"] = "json"

    # API server. 127.0.0.1 = reachable only from this machine (safe default);
    # containers override this with 0.0.0.0 so traffic from outside the container gets in.
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    api_reload: bool = False  # auto-restart on code changes; local development only

    # SQLAlchemy URL, e.g. postgresql+psycopg://user:password@localhost:5432/chess_analytics
    # Required: there is no safe default for credentials. SecretStr keeps the password
    # out of logs and reprs; call .get_secret_value() only where the URL is actually used.
    database_url: SecretStr

    # Chess.com public API. Chess.com asks clients to identify themselves with a
    # User-Agent that includes a way to contact the maintainer. The default points to
    # the project repository; add personal contact details only in your own .env.
    chesscom_base_url: str = "https://api.chess.com/pub"
    chesscom_user_agent: str = (
        "chess-analytics-platform/0.1 (+https://github.com/adarsxh/chess-analytics-platform)"
    )
    chesscom_timeout_seconds: float = Field(default=15.0, gt=0)

    # Lichess public API (https://lichess.org/api). Lichess asks for one request at a
    # time, and a full minute's pause after a 429 (Retry-After is honoured).
    lichess_base_url: str = "https://lichess.org"
    lichess_user_agent: str = (
        "chess-analytics-platform/0.1 (+https://github.com/adarsxh/chess-analytics-platform)"
    )
    # Long enough for one month's NDJSON export to stream in.
    lichess_timeout_seconds: float = Field(default=60.0, gt=0)

    # Daily sync of every linked account (ADR-041), after this hour (UTC) each day.
    # 06:00 UTC is 11:30 in India. Off: CHESS_DAILY_SYNC_ENABLED=false (e.g. the e2e stack).
    daily_sync_enabled: bool = True
    daily_sync_hour_utc: int = Field(default=6, ge=0, le=23)

    # Accounts (ADR-039): how long a sign-in lasts before the user must sign in again.
    session_days: int = Field(default=30, ge=1, le=365)
    # Sign-in limit (ADR-049): this many wrong passwords for one email within the window
    # block that email until the oldest of them is older than the window.
    login_max_failures: int = Field(default=5, ge=1, le=100)
    login_window_minutes: int = Field(default=15, ge=1, le=1440)
    # Password reset (ADR-051): the emailed link's lifetime, and requests per account per hour.
    password_reset_minutes: int = Field(default=30, ge=5, le=1440)
    password_reset_max_per_hour: int = Field(default=3, ge=1, le=20)
    # Per-user limits (ADR-052), over a rolling 24 hours: jobs a user starts (repeat
    # requests for work already queued don't count), and how many accounts they can link.
    quota_syncs_per_day: int = Field(default=30, ge=1)
    quota_game_analyses_per_day: int = Field(default=100, ge=1)
    quota_analyse_all_per_day: int = Field(default=3, ge=1)
    # "Analyse all" queues at most this many games (newest first) per request.
    analyse_all_max_games: int = Field(default=2000, ge=1)
    max_linked_players: int = Field(default=20, ge=1)
    # Where the web app is, for links in emails.
    web_url: str = "http://localhost:3000"

    # Email over SMTP (ADR-051). No host: emails are not sent (only logged as skipped).
    # Locally, compose's Mailpit catches them (http://localhost:8025).
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = True
    mail_from: str = "Chess Analytics <no-reply@chess-analytics.local>"

    # Worker (python -m chess_analytics.worker). The lease is how long a job stays
    # reserved without a heartbeat; heartbeats are sent every lease / 3.
    worker_poll_interval_seconds: float = Field(default=2.0, gt=0)
    worker_lease_seconds: int = Field(default=60, ge=10)

    # Stockfish (ADR-004, ADR-034). Changing nodes, hash or MultiPV creates a new analysis
    # config, so results from different settings are never mixed. Threads is fixed at 1
    # for reproducibility. MultiPV 2 (the second-best line, for "Great" moves) splits the
    # search between two lines: 600k nodes keeps depth ≈ 18.7 (300k with one line gave
    # 18.6), ≈ 1.2 s per position on an Apple M-series core.
    engine_path: str = "stockfish"  # a command on PATH, or an absolute path
    engine_nodes_per_position: int = Field(default=600_000, gt=0)
    engine_hash_mb: int = Field(default=64, ge=1)
    engine_multipv: int = Field(default=2, ge=1, le=2)
    # After each successful sync, the worker queues analysis of the player's N newest games
    # that aren't analysed yet, as background work (ADR-004). 0 turns this off.
    auto_analyse_latest_n: int = Field(default=20, ge=0)

    @field_validator("log_level", mode="before")
    @classmethod
    def _uppercase_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, built once on first call."""
    return Settings()
