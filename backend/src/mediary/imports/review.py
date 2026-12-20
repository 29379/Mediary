"""IMPORT REVIEW: matches and rating conflicts an IMPORTER could not settle on its own.

An item holds candidates (the first one is the importer's proposal). The user confirms
the proposal, picks another candidate or keeps the row unmatched. Importers look up the
decision on their next run through (importer, kind, source_key); imports never wait for it.
"""

import uuid
from collections.abc import Mapping
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from mediary.db import Record, utcnow


class ReviewKind(StrEnum):
    MATCH = "match"  # which WORK a source row is
    CONFLICT = "conflict"  # sources disagree (e.g. ratings); which value wins


class ReviewState(StrEnum):
    OPEN = "open"
    CONFIRMED = "confirmed"  # the proposal (candidate 0) was accepted
    PICKED = "picked"  # another candidate was chosen
    UNMATCHED = "unmatched"  # kept without a match / no change


class ReviewAction(StrEnum):
    CONFIRM = "confirm"
    PICK = "pick"
    KEEP_UNMATCHED = "keep_unmatched"


class ImportReviewItem(Record):
    __tablename__ = "import_review_items"
    __table_args__ = (UniqueConstraint("importer", "kind", "source_key"),)

    importer: Mapped[str]
    kind: Mapped[ReviewKind]
    # The source's own key for the row, so a re-run finds this item instead of adding one.
    source_key: Mapped[str]
    title: Mapped[str]  # a short label for the review screen
    # The source row as imported, for display.
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    candidates: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    state: Mapped[ReviewState] = mapped_column(default=ReviewState.OPEN, index=True)
    # The chosen candidate (None while open or when kept unmatched).
    choice: Mapped[dict[str, Any] | None]
    resolved_at: Mapped[datetime | None]


class InvalidResolutionError(ValueError):
    pass


def queue_review(
    db: Session,
    *,
    importer: str,
    kind: ReviewKind,
    source_key: str,
    title: str,
    payload: dict[str, Any],
    candidates: list[dict[str, Any]],
) -> ImportReviewItem:
    """Add an item, or refresh an open one. A resolved item is returned untouched."""
    item = db.scalar(
        select(ImportReviewItem).where(
            ImportReviewItem.importer == importer,
            ImportReviewItem.kind == kind,
            ImportReviewItem.source_key == source_key,
        )
    )
    if item is None:
        item = ImportReviewItem(importer=importer, kind=kind, source_key=source_key)
        db.add(item)
    elif item.state is not ReviewState.OPEN:
        return item
    item.title = title
    item.payload = payload
    item.candidates = candidates
    db.flush()
    return item


def reopen(item: ImportReviewItem) -> None:
    """Back to OPEN: the facts the decision was made on changed (e.g. a site's score)."""
    item.state = ReviewState.OPEN
    item.choice = None
    item.resolved_at = None


def list_review_items(
    db: Session, state: ReviewState | None = ReviewState.OPEN
) -> list[ImportReviewItem]:
    query = select(ImportReviewItem).order_by(ImportReviewItem.created_at)
    if state is not None:
        query = query.where(ImportReviewItem.state == state)
    return list(db.scalars(query))


def get_review_item(db: Session, item_id: uuid.UUID) -> ImportReviewItem | None:
    return db.get(ImportReviewItem, item_id)


def resolve(
    item: ImportReviewItem,
    action: ReviewAction,
    candidate_index: int | None = None,
    *,
    candidate: dict[str, Any] | None = None,
    fields: Mapping[str, int] | None = None,
) -> None:
    """Record the user's decision. A resolved item may be resolved again (changed mind).

    `pick` takes one of: `candidate_index`; `candidate`, a new candidate found by a manual
    search (added to the item's candidates); or, for a conflict, `fields`, which candidate
    fills each field (e.g. quality and enjoyment), giving the choice `{"fields": {...}}`.
    """
    if action is ReviewAction.PICK and candidate is not None:
        if not candidate:
            raise InvalidResolutionError("the picked candidate is empty")
        item.candidates = [*item.candidates, candidate]
        candidate_index = len(item.candidates) - 1
    if action is ReviewAction.PICK and fields:
        last = len(item.candidates) - 1
        if any(not 0 <= index <= last for index in fields.values()):
            raise InvalidResolutionError(f"field picks need candidate indexes from 0 to {last}")
        item.state = ReviewState.PICKED
        item.choice = {"fields": {name: item.candidates[i] for name, i in fields.items()}}
        item.resolved_at = utcnow()
        return
    if action is ReviewAction.KEEP_UNMATCHED:
        state, choice = ReviewState.UNMATCHED, None
    elif action is ReviewAction.CONFIRM:
        if not item.candidates:
            raise InvalidResolutionError("there is no proposal to confirm")
        state, choice = ReviewState.CONFIRMED, item.candidates[0]
    else:
        if candidate_index is None or not 0 <= candidate_index < len(item.candidates):
            raise InvalidResolutionError(
                f"pick needs a candidate index from 0 to {len(item.candidates) - 1}"
            )
        state, choice = ReviewState.PICKED, item.candidates[candidate_index]
    item.state = state
    item.choice = choice
    item.resolved_at = utcnow()
