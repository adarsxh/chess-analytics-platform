"""FastAPI application factory.

`create_app()` builds a fresh app instance. Using a factory (instead of a module-level
`app = FastAPI()`) means tests can build an app with their own settings, and nothing
happens just by importing this module.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import Depends, FastAPI

from chess_analytics import __version__
from chess_analytics.api.dependencies import get_current_user
from chess_analytics.api.routes import accounts, games, health, jobs, players, stats
from chess_analytics.config import Settings, get_settings
from chess_analytics.logging_setup import configure_logging
from chess_analytics.storage.db import create_db_engine, create_session_factory

log = structlog.get_logger(__name__)

API_V1 = "/api/v1"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Runs once at startup (before `yield`) and once at shutdown (after).
    settings: Settings = app.state.settings
    app.state.engine = create_db_engine(settings)  # lazy: no connection opened yet
    app.state.session_factory = create_session_factory(app.state.engine)
    log.info("api_started", env=settings.env, version=__version__)
    try:
        yield
    finally:
        app.state.engine.dispose()  # close pooled connections cleanly
        log.info("api_stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_format)

    # No interactive docs or schema in production: no need to map the API for strangers.
    docs = settings.env != "production"
    app = FastAPI(
        title="Chess Analytics API",
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.state.settings = settings
    app.include_router(health.router)  # unversioned: infrastructure checks, not clients
    app.include_router(accounts.auth_router, prefix=API_V1)  # open: how you get a token
    app.include_router(accounts.me_router, prefix=API_V1)  # signed in (per route)
    signed_in = [Depends(get_current_user)]  # ADR-039: everything else needs a session
    for router in (players.router, stats.router, stats.me_router, jobs.router, games.router):
        app.include_router(router, prefix=API_V1, dependencies=signed_in)  # decision Q1-a
    return app
