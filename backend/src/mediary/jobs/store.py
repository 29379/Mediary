"""Job table reads and writes. Each function works inside the caller's session."""

import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from mediary.db import utcnow
from mediary.jobs.models import ACTIVE_STATUSES, Job, JobStatus

INTERRUPTED_MESSAGE = "interrupted"
RECENT_LIMIT = 50


def create_job(db: Session, kind: str) -> Job:
    job = Job(kind=kind, status=JobStatus.QUEUED, progress=0.0)
    db.add(job)
    db.flush()
    return job


def get_job(db: Session, job_id: uuid.UUID) -> Job | None:
    return db.get(Job, job_id)


def list_jobs(db: Session, *, active_only: bool) -> list[Job]:
    """Active jobs (oldest first), or the most recent jobs (newest first)."""
    query = select(Job)
    if active_only:
        query = query.where(Job.status.in_(ACTIVE_STATUSES)).order_by(Job.created_at)
    else:
        query = query.order_by(Job.created_at.desc()).limit(RECENT_LIMIT)
    return list(db.scalars(query))


def set_running(db: Session, job_id: uuid.UUID) -> None:
    _set(db, job_id, status=JobStatus.RUNNING)


def set_progress(db: Session, job_id: uuid.UUID, progress: float, message: str | None) -> None:
    _set(db, job_id, progress=min(max(progress, 0.0), 1.0), message=message)


def set_succeeded(db: Session, job_id: uuid.UUID, result: dict[str, Any] | None) -> None:
    _set(db, job_id, status=JobStatus.SUCCEEDED, progress=1.0, result=result)


def set_failed(db: Session, job_id: uuid.UUID, message: str) -> None:
    _set(db, job_id, status=JobStatus.FAILED, message=message)


def fail_interrupted(db: Session) -> int:
    """Jobs left queued or running by a previous process can't resume: mark them failed."""
    result = db.execute(
        update(Job)
        .where(Job.status.in_(ACTIVE_STATUSES))
        .values(status=JobStatus.FAILED, message=INTERRUPTED_MESSAGE, updated_at=utcnow())
    )
    return int(getattr(result, "rowcount", 0))


def _set(db: Session, job_id: uuid.UUID, **values: Any) -> None:
    db.execute(update(Job).where(Job.id == job_id).values(**values, updated_at=utcnow()))
