import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from mediary.api.deps import Db
from mediary.imports import review
from mediary.imports.review import ReviewAction, ReviewKind, ReviewState
from mediary.library import tidy
from mediary.library.enums import Medium, Status
from mediary.library.rules import rating_to_stars
from mediary.preferences.service import display_title, load_preferences

router = APIRouter(prefix="/api/import-review", tags=["import-review"])


class ReviewItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    importer: str
    kind: ReviewKind
    source_key: str
    title: str
    payload: dict[str, Any]
    candidates: list[dict[str, Any]]
    state: ReviewState
    choice: dict[str, Any] | None
    resolved_at: datetime | None
    created_at: datetime


class Resolution(BaseModel):
    """`pick` needs one of: `candidate_index`; `candidate`, a hit from a manual search
    (`GET /api/search`), added to the item's candidates; or, for a conflict, `fields`,
    which candidate fills each field (e.g. `{"quality": 0, "enjoyment": 1}`)."""

    action: ReviewAction
    candidate_index: int | None = None
    candidate: dict[str, Any] | None = None
    fields: dict[str, int] | None = None


@router.get("")
def list_items(db: Db, state: ReviewState | None = ReviewState.OPEN) -> list[ReviewItemOut]:
    """Open items by default; pass another state to see resolved ones."""
    return [ReviewItemOut.model_validate(item) for item in review.list_review_items(db, state)]


class TidySessionOut(BaseModel):
    """A SESSION to tidy: give it a PERIOD (`needs_period`) or split its UNSPLIT ratings.
    Changes go through `PATCH /api/sessions/{id}`."""

    session_id: uuid.UUID
    entry_id: uuid.UUID
    medium: Medium
    title: str
    release_year: int | None
    status: Status
    period_id: uuid.UUID | None
    needs_period: bool
    unsplit: bool
    quality: float | None
    enjoyment: float | None


@router.get("/sessions")
def list_sessions_to_tidy(db: Db) -> list[TidySessionOut]:
    """Finished / dropped undated sessions with no PERIOD, and sessions with UNSPLIT ratings."""
    preferences = load_preferences(db)
    out: list[TidySessionOut] = []
    for session in tidy.sessions_to_tidy(db):
        work = session.entry.work
        out.append(
            TidySessionOut(
                session_id=session.id,
                entry_id=session.entry_id,
                medium=work.medium,
                title=display_title(work.original_title, work.polish_title, preferences),
                release_year=work.release_date.year if work.release_date else None,
                status=session.status,
                period_id=session.period_id,
                needs_period=tidy.needs_period(session),
                unsplit=session.unsplit,
                quality=None if session.quality is None else rating_to_stars(session.quality),
                enjoyment=(
                    None if session.enjoyment is None else rating_to_stars(session.enjoyment)
                ),
            )
        )
    return out


@router.post("/{item_id}/resolve")
def resolve_item(item_id: uuid.UUID, body: Resolution, db: Db) -> ReviewItemOut:
    item = review.get_review_item(db, item_id)
    if item is None:
        raise HTTPException(404, "review item not found")
    try:
        review.resolve(
            item,
            body.action,
            body.candidate_index,
            candidate=body.candidate,
            fields=body.fields,
        )
    except review.InvalidResolutionError as error:
        raise HTTPException(422, str(error)) from error
    db.flush()
    return ReviewItemOut.model_validate(item)
