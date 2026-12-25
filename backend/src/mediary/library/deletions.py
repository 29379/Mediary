"""DELETED ENTRIES (stage 48, ADR-0023): an ENTRY the owner deleted stays deleted.

The owner's delete (`DELETE /api/entries/{id}`) first records what the ENTRY was known by: the
keys of its SESSIONS' IMPORT LINKS (`link:<importer>:<source key>`) and its WORK's external
IDs (`id:<source>:<value>`). No importer creates an ENTRY whose link key or ID is recorded; it
counts the row under `BLOCKED` instead. **Restore** removes the record, and the next import
run brings the ENTRY back. Nothing comes back by itself.

Not the TOMBSTONES (ADR-0019): those have no source keys, are also written by merges and
importers' own deletes, and are pruned after 30 days.
"""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from sqlalchemy import delete, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from mediary.db import Record
from mediary.db.base import utcnow
from mediary.imports.links import ImportLink
from mediary.library.enums import Medium
from mediary.library.models import Entry

BLOCKED: Final = "deleted by you, not re-created"


class DeletedEntry(Record):
    """One ENTRY the owner deleted, and the keys importers knew it by."""

    __tablename__ = "deleted_entries"

    entry_uuid: Mapped[uuid.UUID]  # the deleted ENTRY's id (gone; not a foreign key)
    medium: Mapped[Medium]
    title: Mapped[str]
    year: Mapped[int | None]
    keys: Mapped[list[str]] = mapped_column(default=list)
    deleted_at: Mapped[datetime] = mapped_column(default=utcnow)


def link_key(importer: str, source_key: str) -> str:
    return f"link:{importer}:{source_key}"


def id_key(source: str, value: str) -> str:
    return f"id:{source}:{value}"


def record_deletion(db: Session, entry: Entry) -> DeletedEntry:
    """Remember the ENTRY before the owner's delete removes it (and its IMPORT LINKS)."""
    session_ids = [session.id for session in entry.sessions]
    links = db.scalars(select(ImportLink).where(ImportLink.session_id.in_(session_ids)))
    keys = sorted(
        {link_key(link.importer, link.source_key) for link in links}
        | {id_key(external.source, external.value) for external in entry.work.external_ids}
    )
    work = entry.work
    record = DeletedEntry(
        entry_uuid=entry.id,
        medium=work.medium,
        title=work.original_title,
        year=work.release_date.year if work.release_date else None,
        keys=keys,
    )
    db.add(record)
    return record


@dataclass(frozen=True)
class Deletions:
    """Every recorded key, loaded once per import run."""

    keys: frozenset[str]

    @classmethod
    def load(cls, db: Session) -> "Deletions":
        found: set[str] = set()
        for keys in db.scalars(select(DeletedEntry.keys)):
            found.update(keys or [])
        return cls(frozenset(found))

    def blocked(
        self,
        importer: str | None = None,
        source_keys: Iterable[str] = (),
        ids: Mapping[str, str] | None = None,
    ) -> bool:
        """Whether a row known by these link keys (of `importer`) or IDs was deleted."""
        if importer is not None and any(
            link_key(importer, key) in self.keys for key in source_keys
        ):
            return True
        return any(id_key(source, value) in self.keys for source, value in (ids or {}).items())


def list_deleted(db: Session) -> list[DeletedEntry]:
    return list(db.scalars(select(DeletedEntry).order_by(DeletedEntry.deleted_at.desc())))


def restore(db: Session, record_id: uuid.UUID) -> bool:
    """Forget a deletion, so the next import may bring the ENTRY back. False = unknown.
    The Steam import's own rule (a review item whose game is gone is never re-created,
    stage 24) would still hold the game back, so that item goes too."""
    from mediary.imports.review import ImportReviewItem
    from mediary.imports.steam_owned import IMPORTER as STEAM_IMPORTER

    record = db.get(DeletedEntry, record_id)
    if record is None:
        return False
    app_ids = [key.removeprefix("id:steam:") for key in record.keys if key.startswith("id:steam:")]
    if app_ids:
        db.execute(
            delete(ImportReviewItem).where(
                ImportReviewItem.importer == STEAM_IMPORTER,
                ImportReviewItem.source_key.in_(app_ids),
            )
        )
    db.delete(record)
    db.flush()
    return True
