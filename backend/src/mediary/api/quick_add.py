"""QUICK-ADD route (README §11): create the entry now, metadata and cover in a job."""

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from mediary.api.deps import Jobs
from mediary.api.entries import (
    DuplicateResponse,
    EntryCreate,
    EntryOut,
    Stars,
    duplicate_as_409,
    entry_out,
    new_work,
)
from mediary.jobs import JobContext
from mediary.library import quick_add as logic
from mediary.library.enums import Status

router = APIRouter(prefix="/api/quick-add", tags=["quick-add"])


class DoneIn(BaseModel):
    """Already played: finished or dropped today (so in today's PERIOD), rated and noted."""

    status: Status = Status.FINISHED
    quality: Stars | None = None
    enjoyment: Stars | None = None
    note: str | None = None


class QuickAddIn(EntryCreate):
    """The entry (from a search hit's fields, or typed by hand) and, unless it goes to the
    backlog, how it went (`done`)."""

    done: DoneIn | None = None


class QuickAddOut(BaseModel):
    entry: EntryOut
    job_id: uuid.UUID  # enrichment + cover fetch; poll /api/jobs/{id}


@router.post("", status_code=201, responses={409: {"model": DuplicateResponse}})
def quick_add(body: QuickAddIn, request: Request, jobs: Jobs) -> QuickAddOut:
    """Create the WORK, ENTRY and SESSION, then fetch metadata and the cover in a job.
    409 when one of the external IDs is already in the library."""
    if body.medium not in logic.QUICK_ADD_MEDIA:
        raise HTTPException(422, f"quick-add does not support {body.medium.value} yet")
    done = logic.Done(**body.done.model_dump()) if body.done is not None else None
    if done is not None and done.status not in logic.DONE_STATUSES:
        raise HTTPException(422, "a done entry is finished or dropped")
    sessions = request.app.state.sessions
    settings = request.app.state.settings
    # Committed before the job starts, so the worker thread finds the new rows.
    with sessions.begin() as db, duplicate_as_409():
        entry = logic.quick_add(db, new_work(body), done, date.today())
        entry_id, work_id = entry.id, entry.work_id

    def run(context: JobContext) -> dict[str, Any]:
        # A new ENTRY: its MEDIUM's protected default doesn't hold it back (ADR-0027).
        return logic.run_complete_entry(
            sessions, settings, work_id, entry_id, context.report, new=True
        )

    job_id = jobs.submit("quick-add", run)
    with sessions() as db:
        return QuickAddOut(entry=entry_out(db, entry_id), job_id=job_id)
