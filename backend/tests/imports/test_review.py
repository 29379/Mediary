from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from mediary.imports.review import (
    ImportReviewItem,
    InvalidResolutionError,
    ReviewAction,
    ReviewKind,
    ReviewState,
    list_review_items,
    queue_review,
    resolve,
)

CANDIDATES: list[dict[str, Any]] = [{"work": "a", "title": "Dark Souls"}, {"work": "b"}]


def _queue(db: Session, candidates: list[dict[str, Any]] = CANDIDATES) -> ImportReviewItem:
    return queue_review(
        db,
        importer="letterboxd",
        kind=ReviewKind.MATCH,
        source_key="row-1",
        title="Dark Souls (2011)",
        payload={"Name": "Dark Souls"},
        candidates=candidates,
    )


def test_re_queueing_refreshes_an_open_item(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as db:
        first = _queue(db)
        again = _queue(db, CANDIDATES[:1])

        assert again.id == first.id
        assert again.candidates == CANDIDATES[:1]
        assert len(list_review_items(db)) == 1


def test_a_resolved_item_survives_a_re_run(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as db:
        resolve(_queue(db), ReviewAction.PICK, 1)
    with sessions.begin() as db:
        item = _queue(db, [])

        assert item.state is ReviewState.PICKED
        assert item.choice == {"work": "b"}
        assert list_review_items(db) == []
        assert list_review_items(db, None) == [item]


@pytest.mark.parametrize(
    ("action", "index", "state", "choice"),
    [
        (ReviewAction.CONFIRM, None, ReviewState.CONFIRMED, CANDIDATES[0]),
        (ReviewAction.PICK, 1, ReviewState.PICKED, CANDIDATES[1]),
        (ReviewAction.KEEP_UNMATCHED, None, ReviewState.UNMATCHED, None),
    ],
)
def test_resolve(
    action: ReviewAction, index: int | None, state: ReviewState, choice: dict[str, Any] | None
) -> None:
    item = ImportReviewItem(candidates=CANDIDATES, state=ReviewState.OPEN)
    resolve(item, action, index)

    assert (item.state, item.choice) == (state, choice)
    assert item.resolved_at is not None


@pytest.mark.parametrize(
    ("candidates", "action", "index"),
    [
        ([], ReviewAction.CONFIRM, None),
        (CANDIDATES, ReviewAction.PICK, None),
        (CANDIDATES, ReviewAction.PICK, 2),
        (CANDIDATES, ReviewAction.PICK, -1),
    ],
)
def test_invalid_resolutions(
    candidates: list[dict[str, Any]], action: ReviewAction, index: int | None
) -> None:
    item = ImportReviewItem(candidates=candidates, state=ReviewState.OPEN)
    with pytest.raises(InvalidResolutionError):
        resolve(item, action, index)
    assert item.state is ReviewState.OPEN
