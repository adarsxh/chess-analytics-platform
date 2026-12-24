"""Account endpoints (ADR-039): register, sign in, sign out, and the user's own data.

Every other /api/v1 endpoint requires `Authorization: Bearer <token>`; only register
and login are open.
"""

from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, HTTPException, Response, status

from chess_analytics.api.dependencies import (
    CurrentUserDep,
    MailerDep,
    ProfileFetcherDep,
    SessionDep,
    SessionFactoryDep,
    SettingsDep,
    TokenDep,
)
from chess_analytics.api.schemas import (
    ClaimRequest,
    ClaimResponse,
    Credentials,
    LinkedPlayer,
    LinkPlayerRequest,
    LinkPlayerResponse,
    MeResponse,
    PasswordResetConfirm,
    PasswordResetRequest,
    Platform,
    SignedInResponse,
)
from chess_analytics.config import Settings
from chess_analytics.ingestion.base import PlayerNotFoundError, SourceUnavailableError
from chess_analytics.services import accounts, claims
from chess_analytics.services.mail import Email
from chess_analytics.services.sync import request_sync
from chess_analytics.storage.models.app import User
from chess_analytics.storage.models.core import Player
from chess_analytics.storage.repositories.claims import ClaimRepository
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


@auth_router.post(
    "/password-reset",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Email a password reset link (always 202: never says whether the email has an account)",
)
def request_password_reset(
    body: PasswordResetRequest,
    background: BackgroundTasks,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
    mailer: MailerDep,
) -> dict[str, str]:
    link = accounts.request_password_reset(
        session_factory,
        email=body.email,
        minutes=settings.password_reset_minutes,
        max_per_hour=settings.password_reset_max_per_hour,
    )
    if link is not None:
        # After the response: its timing doesn't reveal whether an email was sent.
        background.add_task(mailer.send, _reset_email(link, settings))
    return {"detail": "if an account has this email, a reset link is on its way"}


@auth_router.post(
    "/password-reset/confirm",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Set a new password with the emailed token (signs out every session)",
)
def confirm_password_reset(
    body: PasswordResetConfirm, session_factory: SessionFactoryDep
) -> Response:
    try:
        accounts.reset_password(session_factory, token=body.token, password=body.password)
    except accounts.InvalidResetError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except accounts.AccountError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _reset_email(link: accounts.ResetLink, settings: Settings) -> Email:
    url = f"{settings.web_url.rstrip('/')}/reset-password?token={link.token}"
    return Email(
        to=link.email,
        subject="Reset your Chess Analytics password",
        text=(
            "Someone (hopefully you) asked to reset the password of your Chess Analytics "
            "account.\n\n"
            f"Set a new password here (the link works once, for {settings.password_reset_minutes} "
            f"minutes):\n{url}\n\n"
            "If it wasn't you, ignore this email: your password stays the same.\n"
        ),
    )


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
    summary="Link a chess account (409 past the per-user maximum)",
)
def link_player(
    body: LinkPlayerRequest,
    user: CurrentUserDep,
    session: SessionDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
) -> LinkPlayerResponse:
    """At most `CHESS_MAX_LINKED_PLAYERS` per user (409 past it, ADR-052): each one is
    synced every day."""
    try:
        player = accounts.link_player(
            session,
            user,
            platform=body.platform,
            username=body.username,
            max_players=settings.max_linked_players,
        )
    except accounts.TooManyPlayersError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    linked = _linked(player)  # read before commit: committing expires the loaded player
    session.commit()
    job_id, _ = request_sync(
        session_factory, platform=linked.platform, username=linked.username, requested_by=user.id
    )
    return LinkPlayerResponse(player=linked, sync_job_id=job_id)


@me_router.delete(
    "/players/{platform}/{username}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Unlink a chess account (its games stay; a verified claim on it ends too)",
)
def unlink_player(
    platform: Platform, username: str, user: CurrentUserDep, session: SessionDep
) -> Response:
    player = GameQueries(session).find_player(platform=platform, username=username)
    if player is None or not UserRepository(session).unlink(user, player):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "this account is not linked")
    repo = ClaimRepository(session)
    claim = repo.open_claim(user.id, player.id)
    if claim is not None:
        repo.revoke([claim.id])
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------- ownership claims (ADR-054) ---


@me_router.get("/claims", response_model=list[ClaimResponse], summary="Your ownership claims")
def list_claims(user: CurrentUserDep, session: SessionDep) -> list[ClaimResponse]:
    return [_claim(view) for view in claims.list_claims(session, user.id)]


@me_router.post(
    "/claims",
    status_code=status.HTTP_201_CREATED,
    response_model=ClaimResponse,
    summary="Start proving you own an account: get a one-time code for its profile",
)
def start_claim(
    body: ClaimRequest,
    user: CurrentUserDep,
    session: SessionDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
) -> ClaimResponse:
    """Saves the account too (within the per-user maximum). Asking again returns the same
    open claim; an expired code is replaced."""
    try:
        accounts.link_player(
            session, user, platform=body.platform, username=body.username,
            max_players=settings.max_linked_players,
        )  # fmt: skip
        session.commit()
        view = claims.start_claim(
            session_factory, user_id=user.id, platform=body.platform, username=body.username
        )
    except accounts.TooManyPlayersError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except claims.TooManyClaimsError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return _claim(view)


@me_router.post(
    "/claims/{claim_id}/check",
    response_model=ClaimResponse,
    summary="Look for the code in the profile now; verified if it's there",
)
def check_claim(
    claim_id: int,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    fetch_profile: ProfileFetcherDep,
) -> ClaimResponse:
    """`found: false` keeps it pending (Chess.com may serve a profile up to a day old, so a
    new code can take a while to show). 429 if checked in the last 20 s; 409 once expired;
    503 if the platform is unavailable."""
    try:
        view = claims.check_claim(
            session_factory, user_id=user.id, claim_id=claim_id, fetch_profile=fetch_profile
        )
    except claims.ClaimNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except claims.ClaimExpiredError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except claims.CheckTooSoonError as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            str(exc),
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc
    except PlayerNotFoundError as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "the platform has no such account (or it is closed)"
        ) from exc
    except SourceUnavailableError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "the platform is not answering right now: try again in a minute",
        ) from exc
    return _claim(view)


@me_router.delete(
    "/claims/{claim_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Withdraw a claim, or give up a verified account (it stays saved)",
)
def remove_claim(
    claim_id: int, user: CurrentUserDep, session_factory: SessionFactoryDep
) -> Response:
    try:
        claims.remove_claim(session_factory, user_id=user.id, claim_id=claim_id)
    except claims.ClaimNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _claim(view: claims.ClaimView) -> ClaimResponse:
    return ClaimResponse(
        claim_id=view.claim_id,
        platform=view.platform,  # type: ignore[arg-type]
        username=view.username,
        status=view.status,  # type: ignore[arg-type]
        code=view.code,
        fields=list(view.fields),
        expires_at=view.expires_at,
        checked_at=view.checked_at,
        verified_at=view.verified_at,
        found=view.found,
    )


def _signed_in(signed_in: accounts.SignedIn) -> SignedInResponse:
    return SignedInResponse(
        token=signed_in.token,
        expires_at=signed_in.expires_at,
        user_id=signed_in.user_id,
        email=signed_in.email,
    )


def _linked(player: Player, *, verified: bool = False) -> LinkedPlayer:
    return LinkedPlayer(
        player_id=player.id,
        platform=player.platform,  # type: ignore[arg-type]
        username=player.username,
        verified=verified,
    )


def _me(session: SessionDep, user: User) -> MeResponse:
    players = UserRepository(session).linked_players(user)
    owned = set(ClaimRepository(session).verified_player_ids(user.id))
    return MeResponse(
        user_id=user.id,
        email=user.email,
        players=[_linked(p, verified=p.id in owned) for p in players],
    )
