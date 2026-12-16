"""Shared FastAPI dependencies. The app lifespan puts the engine and the job queue on state."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from mediary.jobs import JobQueue


def get_db(request: Request) -> Iterator[Session]:
    """One session per request, committed when the handler returns without an error."""
    with request.app.state.sessions.begin() as db:
        yield db


def get_job_queue(request: Request) -> JobQueue:
    queue: JobQueue = request.app.state.jobs
    return queue


Db = Annotated[Session, Depends(get_db)]
Jobs = Annotated[JobQueue, Depends(get_job_queue)]
