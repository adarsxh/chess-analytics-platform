"""Reusable FastAPI dependencies, injected into route handlers with `Depends(...)`."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from chess_analytics.config import Settings
from chess_analytics.ingestion.sources import open_source
from chess_analytics.services.accounts import authenticate
from chess_analytics.services.claims import ProfileFetcher
from chess_analytics.services.mail import Mailer, SmtpMailer
from chess_analytics.storage.models.app import User


def get_app_settings(request: Request) -> Settings:
    """The settings this app instance was created with (see `create_app`)."""
    return request.app.state.settings


def get_engine(request: Request) -> Engine:
    """The database engine created in the app lifespan."""
    return request.app.state.engine


def get_session_factory(request: Request) -> sessionmaker[Session]:
    """For handlers that run a service owning its own transactions."""
    return request.app.state.session_factory


def get_session(
    factory: Annotated[sessionmaker[Session], Depends(get_session_factory)],
) -> Iterator[Session]:
    """One session per request, closed afterwards (read-only handlers)."""
    with factory() as session:
        yield session


def get_mailer(settings: Annotated[Settings, Depends(get_app_settings)]) -> Mailer:
    """How the API sends email (ADR-051); tests override this with a fake."""
    return SmtpMailer(settings)


def get_profile_fetcher(settings: Annotated[Settings, Depends(get_app_settings)]) -> ProfileFetcher:
    """Reads a public profile from Chess.com or Lichess (ownership checks, ADR-054); tests
    override this, so CI never calls the real platforms."""

    def fetch(platform: str, username: str):
        with open_source(platform, settings) as source:
            return source.get_profile(username).payload

    return fetch


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
ProfileFetcherDep = Annotated[ProfileFetcher, Depends(get_profile_fetcher)]
MailerDep = Annotated[Mailer, Depends(get_mailer)]
EngineDep = Annotated[Engine, Depends(get_engine)]
SessionFactoryDep = Annotated[sessionmaker[Session], Depends(get_session_factory)]
SessionDep = Annotated[Session, Depends(get_session)]


# ------------------------------------------------------------------ accounts ---

_bearer = HTTPBearer(auto_error=False)  # we raise our own 401 (with WWW-Authenticate)


def get_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str:
    """The session token from `Authorization: Bearer <token>` (ADR-039)."""
    if credentials is None:
        raise _unauthorized("sign in first")
    return credentials.credentials


def get_current_user(
    token: Annotated[str, Depends(get_token)],
    factory: Annotated[sessionmaker[Session], Depends(get_session_factory)],
) -> User:
    # Its own short session: the user is read and the session closed before the handler
    # runs, so authentication never holds a transaction open around the handler's work.
    with factory() as session:
        user = authenticate(session, token)
        if user is not None:
            session.expunge(user)  # usable after close: only its loaded columns are read
    if user is None:
        raise _unauthorized("session expired or unknown; sign in again")
    return user


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


TokenDep = Annotated[str, Depends(get_token)]
CurrentUserDep = Annotated[User, Depends(get_current_user)]
