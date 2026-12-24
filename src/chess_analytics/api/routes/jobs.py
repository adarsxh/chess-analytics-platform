"""Job status: how clients follow work they requested (e.g. a sync)."""

from fastapi import APIRouter, HTTPException, status

from chess_analytics.api.dependencies import CurrentUserDep, SessionDep
from chess_analytics.api.schemas import JobResponse
from chess_analytics.storage.repositories.jobs import JobRepository

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}", response_model=JobResponse, summary="Status of a job you started")
def get_job(job_id: int, user: CurrentUserDep, session: SessionDep) -> JobResponse:
    """A job you started, or one the system queued (ADR-052). Others' jobs don't exist for
    you, so job ids can't be used to find out what others look up. System jobs (the analysis
    a sync queues, the daily sync) hold only public game data, and asking for work that is
    already queued hands you that job: you must be able to follow it."""
    job = JobRepository(session).get(job_id)
    if job is None or job.requested_by_user_id not in (None, user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"job {job_id} not found")
    return JobResponse.from_job(job)
