"""Account endpoints (ADR-039): register, sign in, sign out, and the user's own data.

Every other /api/v1 endpoint requires `Authorization: Bearer <token>`; only register
and login are open.
"""

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Response, status

from chess_analytics.api.dependencies import (
    CurrentUserDep,
    SessionDep,
    SessionFactoryDep,
    SettingsDep,
    TokenDep,
)
from chess_analytics.api.schemas import (
    Credentials,
    LinkedPlayer,
    LinkPlayerRequest,
    LinkPlayerResponse,
    MeResponse,
    Platform,
    SignedInResponse,
)
from chess_analytics.services import accounts
from chess_analytics.services.sync import request_sync
from chess_analytics.storage.models.app import User
from chess_analytics.storage.models.core import Player
from chess_analytics.storage.repositories.queries import GameQueries
from chess_analytics.storage.repositories.users import UserRepository

auth_router = APIRouter(prefix="/auth", tags=["accounts"])
me_router = APIRouter(prefix="/me", tags=["accounts"])


@auth_router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=SignedInResponse,
    summary="Create an account and sign in",
)
def register(
    body: Credentials, session_factory: SessionFactoryDep, settings: SettingsDep
) -> SignedInResponse:
    try:
        signed_in = accounts.register(
            session_factory,
            email=body.email,
            password=body.password,
            session_days=settings.session_days,
        )
    except accounts.EmailTakenError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except accounts.AccountError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return _signed_in(signed_in)


@auth_router.post(
    "/login",
    response_model=SignedInResponse,
    summary="Sign in (429 + Retry-After after too many wrong passwords, ADR-049)",
)
def login(
    body: Credentials, session_factory: SessionFactoryDep, settings: SettingsDep
) -> SignedInResponse:
    try:
        signed_in = accounts.login(
            session_factory,
            email=body.email,
            password=body.password,
            session_days=settings.session_days,
            limit=accounts.LoginLimit(
                max_failures=settings.login_max_failures,
                window=timedelta(minutes=settings.login_window_minutes),
            ),
        )
    except accounts.TooManyFailuresError as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            str(exc),
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc
    except accounts.InvalidCredentialsError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    return _signed_in(signed_in)


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Sign out")
def logout(token: TokenDep, session: SessionDep) -> Response:
    accounts.logout(session, token)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@me_router.get("", response_model=MeResponse, summary="The signed-in user and their accounts")
def me(user: CurrentUserDep, session: SessionDep) -> MeResponse:
    return _me(session, user)


@me_router.post(
    "/players",
    status_code=status.HTTP_201_CREATED,
    response_model=LinkPlayerResponse,
    summary="Link a chess account",
)
def link_player(
    body: LinkPlayerRequest,
    user: CurrentUserDep,
    session: SessionDep,
    session_factory: SessionFactoryDep,
) -> LinkPlayerResponse:
    player = accounts.link_player(session, user, platform=body.platform, username=body.username)
    linked = _linked(player)  # read before commit: committing expires the loaded player
    session.commit()
    job_id, _ = request_sync(session_factory, platform=linked.platform, username=linked.username)
    return LinkPlayerResponse(player=linked, sync_job_id=job_id)


@me_router.delete(
    "/players/{platform}/{username}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Unlink a chess account (its games stay)",
)
def unlink_player(
    platform: Platform, username: str, user: CurrentUserDep, session: SessionDep
) -> Response:
    player = GameQueries(session).find_player(platform=platform, username=username)
    if player is None or not UserRepository(session).unlink(user, player):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "this account is not linked")
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _signed_in(signed_in: accounts.SignedIn) -> SignedInResponse:
    return SignedInResponse(
        token=signed_in.token,
        expires_at=signed_in.expires_at,
        user_id=signed_in.user_id,
        email=signed_in.email,
    )


def _linked(player: Player) -> LinkedPlayer:
    return LinkedPlayer(
        player_id=player.id,
        platform=player.platform,  # type: ignore[arg-type]
        username=player.username,
    )


def _me(session: SessionDep, user: User) -> MeResponse:
    players = UserRepository(session).linked_players(user)
    return MeResponse(user_id=user.id, email=user.email, players=[_linked(p) for p in players])
