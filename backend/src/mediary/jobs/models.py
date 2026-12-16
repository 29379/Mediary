"""The job table: one row per background job (imports, metadata and cover fetches)."""

from enum import StrEnum
from typing import Any

from sqlalchemy.orm import Mapped, mapped_column

from mediary.db import Record


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


ACTIVE_STATUSES = (JobStatus.QUEUED, JobStatus.RUNNING)


class Job(Record):
    __tablename__ = "jobs"

    kind: Mapped[str] = mapped_column(index=True)
    status: Mapped[JobStatus] = mapped_column(default=JobStatus.QUEUED, index=True)
    # 0.0-1.0; reaches 1.0 when the job succeeds.
    progress: Mapped[float] = mapped_column(default=0.0)
    message: Mapped[str | None]
    result: Mapped[dict[str, Any] | None]
