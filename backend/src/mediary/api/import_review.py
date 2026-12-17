import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from mediary.api.deps import Db
from mediary.imports import review
from mediary.imports.review import ReviewAction, ReviewKind, ReviewState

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
