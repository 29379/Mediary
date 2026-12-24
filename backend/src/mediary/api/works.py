"""WORK edit routes (stage 29; thin, logic in mediary.library.work_edit).

Each edit locks the fields it changes (`mediary.library.locks`) and returns the WORK's
entry as the entry page shows it.
"""

import uuid
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from mediary.api.deps import Db
from mediary.api.entries import DuplicateResponse, EntryOut, changes_of, duplicate_as_409, entry_out
from mediary.library import work_edit
from mediary.library.enums import DatePrecision
from mediary.library.models import Work
from mediary.security.ids import id_sources

router = APIRouter(prefix="/api/works", tags=["works"])


class WorkPatch(BaseModel):
    """Only the fields sent change, and each one sent is locked. A release date without a
    precision means `day`; `release_date: null` makes it unknown."""

    original_title: str | None = Field(default=None, min_length=1)
    polish_title: str | None = None
    release_date: date | None = None
    release_precision: DatePrecision | None = None
    length: float | None = Field(default=None, ge=0)
    # The makers (artists, authors, directors...); an empty list clears them.
    creators: list[str] | None = Field(default=None, max_length=20)


class ExternalIdsIn(BaseModel):
    """The WORK's external IDs as they should be: source → ID."""

    external_ids: dict[str, str]


class RevertIn(BaseModel):
    """A locked field: `original_title`, `polish_title`, `release_date`, `length`,
    `creators` or `ids:<source>`."""

    field: str


def _work(db: Session, work_id: uuid.UUID) -> tuple[Work, uuid.UUID]:
    """The WORK and its ENTRY's id (404 when there is none)."""
    work = db.get(Work, work_id)
    if work is None or work.entry is None:
        raise HTTPException(404, f"work {work_id} not found")
    return work, work.entry.id


@router.get("/id-sources")
def list_id_sources() -> list[str]:
    """The SOURCES an external ID can be added for (each has its own ID pattern)."""
    return id_sources()


@router.patch("/{work_id}", responses={422: {"description": "invalid value"}})
def update_work(work_id: uuid.UUID, body: WorkPatch, db: Db) -> EntryOut:
    """Edit the title, Polish title, release date (+ precision), LENGTH or creators; each sent
    field is locked against enrichment, the refresh and importers."""
    work, entry_id = _work(db, work_id)
    changes = changes_of(body)
    if changes.get("original_title", "") is None:
        del changes["original_title"]
    try:
        work_edit.update_work(db, work, changes)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return entry_out(db, entry_id)


@router.put(
    "/{work_id}/external-ids",
    responses={409: {"model": DuplicateResponse}, 422: {"description": "invalid ID"}},
)
def set_external_ids(work_id: uuid.UUID, body: ExternalIdsIn, db: Db) -> EntryOut:
    """Replace the external IDs (add / change / remove). An ID must match its SOURCE's
    pattern (422); one another WORK has answers 409 with that entry."""
    work, entry_id = _work(db, work_id)
    with duplicate_as_409():
        try:
            work_edit.set_external_ids(db, work, body.external_ids)
        except work_edit.IdTakenError:
            raise
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
    return entry_out(db, entry_id)


@router.post("/{work_id}/revert", responses={422: {"description": "not a lockable field"}})
def revert_field(work_id: uuid.UUID, body: RevertIn, db: Db) -> EntryOut:
    """ "Revert to fetched": the field gets its fetched value back and is unlocked."""
    work, entry_id = _work(db, work_id)
    try:
        work_edit.revert_field(db, work, body.field)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return entry_out(db, entry_id)
