"""The user's edits of a WORK (README §11, stage 29): title, Polish title, release date,
LENGTH, creators (beta round) and external IDs. Every edited field is locked
(`mediary.library.locks`), so enrichment, the refresh and importers leave it as edited;
`revert_field` undoes that.

Functions change the session they are given and flush; the caller commits.
"""

import uuid
from collections.abc import Mapping
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from mediary.library import locks
from mediary.library.enums import DatePrecision
from mediary.library.models import Entry, Work, WorkExternalId
from mediary.library.service import DuplicateWorkError, normalise_date
from mediary.security.ids import id_sources, is_valid_id


class IdTakenError(DuplicateWorkError):
    """The ID belongs to another WORK; the message names its title."""

    def __init__(self, source: str, value: str, entry_id: uuid.UUID | None, title: str) -> None:
        super().__init__(source, value, entry_id)
        self.args = (
            f"{source}:{value} already belongs to {title!r}; open that entry, or use "
            "Merge into… if the two are the same work",
        )


EDITABLE = frozenset({"original_title", "polish_title", "release_date", "length", "creators"})


def update_work(db: Session, work: Work, changes: Mapping[str, Any]) -> Work:
    """Apply the sent fields and lock each. `release_date` goes with `release_precision`
    (day when left out; no date = unknown). A blank title is refused (ValueError)."""
    if "original_title" in changes:
        title = str(changes["original_title"] or "").strip()
        if not title:
            raise ValueError("the title cannot be empty")
        locks.edit(work, "original_title", title)
    if "polish_title" in changes:
        polish = str(changes["polish_title"] or "").strip() or None
        locks.edit(work, "polish_title", polish)
    if "release_date" in changes or "release_precision" in changes:
        day = changes.get("release_date", work.release_date)
        precision = changes.get("release_precision") or (
            DatePrecision.DAY if day is not None else DatePrecision.UNKNOWN
        )
        locks.edit(work, "release_date", normalise_date(day, precision))
    if "length" in changes:
        length = changes["length"]
        if length is not None and length < 0:
            raise ValueError("LENGTH cannot be negative")
        locks.edit(work, "length", length)
    if "creators" in changes:
        names = [str(name).strip() for name in changes["creators"] or []]
        locks.creator_key(work)  # ValueError for a MEDIUM without creators
        locks.edit(work, locks.CREATORS, list(dict.fromkeys(name for name in names if name)))
    db.flush()
    return work


def set_external_ids(db: Session, work: Work, wanted: Mapping[str, str]) -> Work:
    """Make the WORK's external IDs exactly `wanted` (add / change / remove). Every SOURCE
    whose ID changed is locked. A SOURCE without its own pattern, or a value that fails it,
    is a ValueError (422); an ID another WORK has is an `IdTakenError` naming that
    ENTRY (409)."""
    have = {external.source: external for external in work.external_ids}
    allowed = set(id_sources()) | set(have)
    cleaned = {str(s).strip(): str(v).strip() for s, v in wanted.items()}
    for source, value in cleaned.items():
        if source not in allowed:
            raise ValueError(f"{source!r} is not a known ID source")
        if not is_valid_id(source, value):
            raise ValueError(f"{value[:80]!r} is not a valid {source} ID")
        owner = db.execute(
            select(WorkExternalId.work_id, Entry.id, Work.original_title)
            .join(Work, Work.id == WorkExternalId.work_id)
            .outerjoin(Entry, Entry.work_id == WorkExternalId.work_id)
            .where(WorkExternalId.source == source, WorkExternalId.value == value)
        ).first()
        if owner is not None and owner[0] != work.id:
            raise IdTakenError(source, value, owner[1], owner[2])
    for source, external in have.items():
        if cleaned.get(source) != external.value:
            work.external_ids.remove(external)
            locks.lock_id(work, source)
    db.flush()  # a changed value's old row is gone before the new one goes in
    for source, value in cleaned.items():
        if source not in have or have[source].value != value:
            work.external_ids.append(WorkExternalId(source=source, value=value))
            locks.lock_id(work, source)
    db.flush()
    return work


def revert_field(db: Session, work: Work, field: str) -> Work:
    """ "Revert to fetched": `field` (one of EDITABLE, or `ids:<source>`) gets its fetched
    value back and is unlocked; the next Enrich / refresh may fill it again."""
    if field not in EDITABLE and not field.startswith(locks.ID_PREFIX):
        raise ValueError(f"{field!r} cannot be reverted")
    locks.revert(work, field)
    db.flush()
    return work
