"""IMPORT LINKS: which SESSION a source row became, so a re-run updates instead of duplicating."""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship, selectinload

from mediary.db import Record
from mediary.library.models import Entry, EntrySession


class ImportLink(Record):
    """One source row of one IMPORTER, keyed on the source's own key for that row."""

    __tablename__ = "import_links"
    __table_args__ = (UniqueConstraint("importer", "source_key"),)

    importer: Mapped[str]
    source_key: Mapped[str]
    # Deleting the session deletes the link; a re-run then imports the row again.
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )

    session: Mapped[EntrySession] = relationship()


def load_links(db: Session, importer: str) -> dict[str, EntrySession]:
    """Every linked session of `importer` by source key, with entry, work and siblings loaded."""
    links = db.scalars(
        select(ImportLink)
        .where(ImportLink.importer == importer)
        .options(
            selectinload(ImportLink.session).selectinload(EntrySession.imported_scores),
            selectinload(ImportLink.session)
            .selectinload(EntrySession.entry)
            .options(selectinload(Entry.work), selectinload(Entry.sessions)),
        )
    )
    return {link.source_key: link.session for link in links}
