"""Helpers for the PROTECTED-entry and DELETED ENTRY tests (stage 48, ADR-0023)."""

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

# Every table holding an ENTRY's data (README §5): a protected ENTRY's rows must not change.
ENTRY_TABLES = (
    "works",
    "work_external_ids",
    "entries",
    "sessions",
    "imported_scores",
    "copies",
    "want_lines",
    "covers",
    "import_links",
    "hof_all_time",
    "hof_period_favourites",
)

type Snapshot = dict[str, list[tuple[object, ...]]]


def entry_data(sessions: sessionmaker[Session]) -> Snapshot:
    """Every row and column of `ENTRY_TABLES` (`updated_at` included), in id order."""
    with sessions() as db:
        return {
            table: [tuple(row) for row in db.execute(text(f"SELECT * FROM {table} ORDER BY id"))]
            for table in ENTRY_TABLES
        }


def set_protected(sessions: sessionmaker[Session], value: bool | None) -> None:
    """Every ENTRY's own switch, by raw SQL (so `updated_at` stays as it is)."""
    with sessions.begin() as db:
        db.execute(text("UPDATE entries SET protected = :value"), {"value": value})


def owner_delete(sessions: sessionmaker[Session], title: str) -> None:
    """Delete the ENTRY of `title` as `DELETE /api/entries/{id}` does: recorded first."""
    from sqlalchemy import select

    from mediary.library import deletions, service
    from mediary.library.models import Entry, Work

    with sessions.begin() as db:
        entry = db.scalars(select(Entry).join(Work).where(Work.original_title == title)).one()
        deletions.record_deletion(db, entry)
        service.delete_entry(db, entry)


def restore_all(sessions: sessionmaker[Session]) -> None:
    from mediary.library import deletions

    with sessions.begin() as db:
        for record in deletions.list_deleted(db):
            deletions.restore(db, record.id)


def titles(sessions: sessionmaker[Session]) -> set[str]:
    with sessions() as db:
        return set(db.scalars(text("SELECT original_title FROM works")))
