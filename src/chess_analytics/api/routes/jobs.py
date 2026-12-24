"""Job status: how clients follow work they requested (e.g. a sync)."""

from fastapi import APIRouter, HTTPException, status

from chess_analytics.api.dependencies import CurrentUserDep, SessionDep
from chess_analytics.api.schemas import JobResponse
from chess_analytics.storage.repositories.jobs import JobRepository

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}", response_model=JobResponse, summary="Status of a job you started")
def get_job(job_id: int, user: CurrentUserDep, session: SessionDep) -> JobResponse:
    """Only the user who started a job sees it (ADR-052); for anyone else it doesn't exist,
    so job ids can't be used to find out what others look up."""
    job = JobRepository(session).get(job_id)
    if job is None or job.requested_by_user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"job {job_id} not found")
    return JobResponse.from_job(job)
