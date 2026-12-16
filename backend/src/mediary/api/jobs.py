import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from mediary.api.deps import Db
from mediary.jobs import JobStatus, store

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    status: JobStatus
    progress: float
    message: str | None
    result: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


@router.get("")
def list_jobs(db: Db, active: bool = False) -> list[JobOut]:
    """Queued and running jobs with `?active=1`, otherwise the most recent ones."""
    return [JobOut.model_validate(job) for job in store.list_jobs(db, active_only=active)]


@router.get("/{job_id}")
def get_job(job_id: uuid.UUID, db: Db) -> JobOut:
    job = store.get_job(db, job_id)
    if job is None:
        raise HTTPException(404, "job not found")
    return JobOut.model_validate(job)
