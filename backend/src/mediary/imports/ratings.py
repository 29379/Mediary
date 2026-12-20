"""Imported ratings (README §5): an IMPORTER's score kept as an IMPORTED SCORE, copied into
both ratings (UNSPLIT), and a rating CONFLICT in IMPORT REVIEW when it disagrees with UNSPLIT
ratings already there. Shared by the saved-page, Letterboxd and Filmweb IMPORTERS.

- no ratings yet → both copied from the score, flagged UNSPLIT;
- split by the user → never touched;
- UNSPLIT and different → a CONFLICT item (candidate 0 = the current ratings, candidate 1 =
  this source's); the decision is applied on the next run, and asked again when the source's
  score has changed since (K.9).
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from mediary.imports.report import ImportReport
from mediary.imports.review import ImportReviewItem, ReviewKind, ReviewState, queue_review, reopen
from mediary.library.models import EntrySession, ImportedScore
from mediary.library.rules import MAX_RATING, MIN_RATING


@dataclass(frozen=True)
class ScoreSource:
    """Where imported scores come from: the IMPORTER name (also the IMPORTED SCORE source and
    the review items' importer), a label for people, and the source's rating scale."""

    importer: str
    label: str
    scale_min: float
    scale_max: float
    zero_unrated: bool = False  # a 0 means "no score"


def to_rating(value: float, source: ScoreSource) -> int | None:
    """A source score → the stored 1-10 (half stars), rounded half up; None = not rated."""
    if value == 0 and source.zero_unrated:
        return None
    rating = math.floor(value * MAX_RATING / source.scale_max + 0.5)
    return min(max(rating, MIN_RATING), MAX_RATING)


def stars_text(rating: int) -> str:
    return f"{rating / 2:g} ★"


def decided_site_rating(decision: ImportReviewItem) -> int | None:
    """The source's rating when the conflict was queued (candidate 1; candidate 0 is the
    library's own)."""
    if len(decision.candidates) < 2:
        return None
    rating = decision.candidates[1].get("rating")
    return rating if isinstance(rating, int) else None


def conflict_ratings(choice: Mapping[str, Any]) -> tuple[int, int, bool] | None:
    """(quality, enjoyment, unsplit) from a conflict decision: `{"fields": {...}}` takes each
    rating from its candidate (still UNSPLIT only when both come from one candidate); a
    picked candidate fills both."""
    fields = choice.get("fields")
    if isinstance(fields, Mapping):
        quality, enjoyment = fields.get("quality"), fields.get("enjoyment")
        if not isinstance(quality, Mapping) or not isinstance(enjoyment, Mapping):
            return None
        picked: tuple[Any, Any, bool] = (
            quality.get("rating"),
            enjoyment.get("rating"),
            quality == enjoyment,
        )
    else:
        rating = choice.get("rating")
        picked = (rating, rating, True)
    quality, enjoyment, unsplit = picked
    if not (_valid_rating(quality) and _valid_rating(enjoyment)):
        return None
    return int(quality), int(enjoyment), unsplit


def _valid_rating(value: object) -> bool:
    return (
        isinstance(value, int) and not isinstance(value, bool) and MIN_RATING <= value <= MAX_RATING
    )


def set_imported_score(
    session: EntrySession, source: ScoreSource, value: float, rated_on: date | None
) -> bool:
    """Keep the source's raw score on the SESSION (one per source, updated in place)."""
    score = next((s for s in session.imported_scores if s.source == source.importer), None)
    if score is None:
        session.imported_scores.append(
            ImportedScore(
                source=source.importer,
                value=value,
                scale_min=source.scale_min,
                scale_max=source.scale_max,
                rated_on=rated_on,
            )
        )
        return True
    changed = False
    if score.value != value:
        score.value = value
        changed = True
    if rated_on is not None and score.rated_on != rated_on:
        score.rated_on = rated_on
        changed = True
    return changed


@dataclass(frozen=True)
class ScoredRow:
    """One imported score for one SESSION: `key` is the review items' source key."""

    key: str
    title: str
    value: float
    rating: int
    payload: Mapping[str, Any]


def apply_rating(
    db: Session,
    session: EntrySession,
    source: ScoreSource,
    row: ScoredRow,
    decision: ImportReviewItem | None,
    report: ImportReport,
) -> bool:
    """Set the SESSION's ratings from the score by the rules above; True when they changed."""
    rating = row.rating
    if session.quality is None and session.enjoyment is None:
        session.quality = session.enjoyment = rating
        session.unsplit = True
        report.count("ratings set")
        return True
    if (session.quality, session.enjoyment) == (rating, rating):
        return False
    if not session.unsplit:
        report.count("your own ratings kept")
        return False
    if decision is not None and decision.state is not ReviewState.OPEN:
        if decided_site_rating(decision) == rating:
            return _apply_conflict(session, decision, row, report)
        # The source's score changed since the decision: ask again (K.9).
        reopen(decision)
        report.count("changed site ratings reopened")
    _queue_conflict(db, session, source, row)
    report.count("rating conflicts sent to review")
    return False


def _queue_conflict(
    db: Session, session: EntrySession, source: ScoreSource, row: ScoredRow
) -> None:
    current = session.quality if session.quality is not None else session.enjoyment
    assert current is not None
    origin = ", ".join(
        sorted({s.source for s in session.imported_scores if s.source != source.importer})
    )
    candidates = [
        {"source": origin or "Mediary", "value": stars_text(current), "rating": current},
        {
            "source": source.label,
            "value": f"{stars_text(row.rating)} ({row.value:g} of {source.scale_max:g})",
            "rating": row.rating,
        },
    ]
    queue_review(
        db,
        importer=source.importer,
        kind=ReviewKind.CONFLICT,
        source_key=row.key,
        title=f"{row.title}: rating",
        payload=dict(row.payload),
        candidates=candidates,
    )


def _apply_conflict(
    session: EntrySession, decision: ImportReviewItem, row: ScoredRow, report: ImportReport
) -> bool:
    if decision.state in (ReviewState.UNMATCHED, ReviewState.CONFIRMED) or not decision.choice:
        return False  # keep the current ratings (candidate 0)
    picked = conflict_ratings(decision.choice)
    if picked is None:
        report.warn(f"{row.title!r}: the review decision has no usable rating")
        return False
    quality, enjoyment, unsplit = picked
    if (session.quality, session.enjoyment, session.unsplit) == picked:
        return False
    session.quality, session.enjoyment, session.unsplit = quality, enjoyment, unsplit
    report.count("review decisions applied")
    return True
