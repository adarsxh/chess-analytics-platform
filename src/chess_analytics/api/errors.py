"""HTTP errors shared by several routers."""

from fastapi import HTTPException, status

from chess_analytics.services.quotas import QuotaExceededError


def too_many(exc: QuotaExceededError) -> HTTPException:
    """A per-user limit (ADR-052): 429, with when to try again."""
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        str(exc),
        headers={"Retry-After": str(exc.retry_after_seconds)},
    )
