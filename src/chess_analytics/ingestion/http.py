"""HTTP with retries, shared by every platform adapter.

One policy for all platforms: retry network errors, 429 and 5xx with exponential
backoff (honouring the server's Retry-After), give up after MAX_ATTEMPTS and report
SourceUnavailableError. Other statuses are returned for the adapter to interpret.
"""

import time
from collections.abc import Callable

import httpx2
import structlog
from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception_type,
    retry_if_result,
    stop_after_attempt,
    wait_exponential_jitter,
)

from chess_analytics.ingestion.base import SourceUnavailableError

MAX_ATTEMPTS = 4  # 1 request + 3 retries
MAX_RETRY_AFTER_SECONDS = 60.0  # never let a server header stall us longer than this

log = structlog.get_logger(__name__)


def is_retryable(response: httpx2.Response) -> bool:
    """429 = rate limited, 5xx = server trouble. Other errors will not fix themselves."""
    return response.status_code == 429 or response.status_code >= 500


_backoff = wait_exponential_jitter(initial=1, max=30)  # ~1s, 2s, 4s ... plus random jitter


def _wait(state: RetryCallState) -> float:
    """Honour the server's Retry-After (in seconds) if present, else back off exponentially."""
    outcome = state.outcome
    if outcome is not None and not outcome.failed:
        retry_after = outcome.result().headers.get("retry-after", "")
        if retry_after.isdigit():
            return min(float(retry_after), MAX_RETRY_AFTER_SECONDS)
    return _backoff(state)


def _last_outcome(state: RetryCallState) -> httpx2.Response:
    """When retries run out: return the last response, or re-raise the last exception."""
    assert state.outcome is not None
    return state.outcome.result()


class RetryingHttp:
    """GET with the shared retry policy. `event` names the retry log line per platform."""

    def __init__(
        self,
        http: httpx2.Client,
        *,
        event: str,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = http

        def log_retry(state: RetryCallState) -> None:
            outcome = state.outcome
            assert outcome is not None and state.next_action is not None
            log.warning(
                event,
                url=str(state.args[0]) if state.args else None,
                attempt=state.attempt_number,
                wait_seconds=round(state.next_action.sleep, 2),
                cause=repr(outcome.exception()) if outcome.failed else outcome.result().status_code,
            )

        self._retrying = Retrying(
            retry=retry_if_exception_type(httpx2.TransportError) | retry_if_result(is_retryable),
            wait=_wait,
            stop=stop_after_attempt(MAX_ATTEMPTS),
            sleep=sleep,
            before_sleep=log_retry,
            retry_error_callback=_last_outcome,
        )

    def get(self, url: str, headers: dict[str, str] | None = None) -> httpx2.Response:
        """GET with retries. Raises SourceUnavailableError if the API stays unhealthy."""
        try:
            response = self._retrying(self._http.get, url, headers=headers)
        except httpx2.TransportError as exc:  # network failure or timeout, every attempt
            raise SourceUnavailableError(f"GET {url} failed: {exc!r}") from exc
        if is_retryable(response):
            raise SourceUnavailableError(
                f"GET {url} returned {response.status_code} after {MAX_ATTEMPTS} attempts"
            )
        return response

    def close(self) -> None:
        self._http.close()
