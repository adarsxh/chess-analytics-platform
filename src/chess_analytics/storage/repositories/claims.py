"""Claims to own chess accounts (ADR-054). Never commits: services own transactions."""

from collections.abc import Sequence

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from chess_analytics.storage.models.app import ProfileClaim
from chess_analytics.storage.models.core import Player


class ClaimRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, *, user_id: int, player_id: int, code: str, expires_at) -> ProfileClaim:
        claim = ProfileClaim(user_id=user_id, player_id=player_id, code=code, expires_at=expires_at)
        self._session.add(claim)
        self._session.flush()
        return claim

    def get(self, user_id: int, claim_id: int, *, lock: bool = False) -> ProfileClaim | None:
        """The user's claim with this id (another user's reads as none)."""
        statement = select(ProfileClaim).where(
            ProfileClaim.id == claim_id, ProfileClaim.user_id == user_id
        )
        return self._session.scalar(statement.with_for_update() if lock else statement)

    def open_claim(self, user_id: int, player_id: int) -> ProfileClaim | None:
        """The user's pending or verified claim on this player, if any."""
        return self._session.scalar(
            select(ProfileClaim).where(
                ProfileClaim.user_id == user_id,
                ProfileClaim.player_id == player_id,
                ProfileClaim.status.in_(("pending", "verified")),
            )
        )

    def pending_count(self, user_id: int, now) -> int:
        return (
            self._session.scalar(
                select(func.count())
                .select_from(ProfileClaim)
                .where(
                    ProfileClaim.user_id == user_id,
                    ProfileClaim.status == "pending",
                    ProfileClaim.expires_at > now,
                )
            )
            or 0
        )

    def open_claims(self, user_id: int) -> list[tuple[ProfileClaim, Player]]:
        rows = self._session.execute(
            select(ProfileClaim, Player)
            .join(Player, Player.id == ProfileClaim.player_id)
            .where(
                ProfileClaim.user_id == user_id,
                ProfileClaim.status.in_(("pending", "verified")),
            )
            .order_by(Player.platform, func.lower(Player.username))
        )
        return [(claim, player) for claim, player in rows]

    def verified_player_ids(self, user_id: int) -> list[int]:
        """The players this user has proven they own."""
        return list(
            self._session.scalars(
                select(ProfileClaim.player_id).where(
                    ProfileClaim.user_id == user_id, ProfileClaim.status == "verified"
                )
            )
        )

    def is_verified_owner(self, user_id: int, player_id: int) -> bool:
        return player_id in self.verified_player_ids(user_id)

    def revoke(self, claim_ids: Sequence[int]) -> None:
        if claim_ids:
            self._session.execute(
                update(ProfileClaim)
                .where(ProfileClaim.id.in_(claim_ids))
                .values(status="revoked")
                .execution_options(synchronize_session=False)
            )

    def verified_claims_on(self, player_id: int) -> list[ProfileClaim]:
        return list(
            self._session.scalars(
                select(ProfileClaim)
                .where(ProfileClaim.player_id == player_id, ProfileClaim.status == "verified")
                .with_for_update()
            )
        )
