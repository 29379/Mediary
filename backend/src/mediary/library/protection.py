"""PROTECTED entries (stage 48, ADR-0023): what no automatic process may change.

Three levels, the lower one winning:

1. a **field lock** (`mediary.library.locks`, ADR-0009) keeps one WORK field as the owner set
   it, even on an unprotected ENTRY (a lock only ever adds protection);
2. the **ENTRY's own switch** (`Entry.protected`: True / False);
3. the **MEDIUM's default** (`Preferences.protected_by_default`, off unless set), for an ENTRY
   whose switch is None.

A protected ENTRY is skipped as a whole by enrichment, the TMDB refresh, every importer and
the bulk cover jobs: its WORK, SESSIONS, COPIES, want lines and covers stay as they are. Each
writer counts it in its report under `SKIPPED`. Migration `0024` switched every ENTRY that
existed then to True; new ENTRIES start with None.

**A new ENTRY** (ADR-0027, stage 51): the import run or QUICK-ADD that creates an ENTRY, and
its completion (metadata + cover), pass `new=True`. Only an explicit switch (True) protects
it then: the MEDIUM's default starts to apply once that work is done. Nothing is stored.
"""

import uuid
from collections.abc import Mapping
from typing import Final

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.orm import Session

from mediary.library.enums import Medium
from mediary.library.models import Entry, Work
from mediary.preferences.service import load_preferences

SKIPPED: Final = "protected, skipped"

type Defaults = Mapping[Medium, bool]


class ProtectedError(RuntimeError):
    """An action that would change a protected ENTRY (unprotect it first)."""


def load_defaults(db: Session) -> dict[Medium, bool]:
    """Every MEDIUM's default switch (off unless the owner set it)."""
    stored = load_preferences(db).protected_by_default
    return {medium: stored.get(medium, False) for medium in Medium}


def effective(flag: bool | None, medium: Medium, defaults: Defaults, *, new: bool = False) -> bool:
    """The ENTRY's own switch, else its MEDIUM's default. For a `new` ENTRY (being created or
    completed by the run that made it) only the own switch counts (ADR-0027)."""
    if flag is not None:
        return flag
    return False if new else defaults.get(medium, False)


def is_protected(entry: Entry, defaults: Defaults, *, new: bool = False) -> bool:
    return effective(entry.protected, entry.work.medium, defaults, new=new)


def entry_is_protected(db: Session, entry_id: uuid.UUID, *, new: bool = False) -> bool:
    """One ENTRY's state, read fresh (a job checks it again inside its write)."""
    row = db.execute(
        select(Entry.protected, Work.medium).join(Work).where(Entry.id == entry_id)
    ).first()
    return row is not None and effective(row[0], row[1], load_defaults(db), new=new)


def work_is_protected(db: Session, work_id: uuid.UUID, *, new: bool = False) -> bool:
    entry_id = db.scalar(select(Entry.id).where(Entry.work_id == work_id))
    return entry_id is not None and entry_is_protected(db, entry_id, new=new)


def _condition(defaults: Defaults) -> ColumnElement[bool]:
    on = [medium for medium, value in defaults.items() if value]
    return or_(
        Entry.protected.is_(True),
        Entry.protected.is_(None) & Work.medium.in_(on),
    )


def protected_entry_ids(db: Session) -> set[uuid.UUID]:
    """Every protected ENTRY, in one query."""
    query = select(Entry.id).join(Work).where(_condition(load_defaults(db)))
    return set(db.scalars(query))


def protected_work_ids(db: Session) -> set[uuid.UUID]:
    """The WORKS of every protected ENTRY, in one query."""
    query = select(Entry.work_id).join(Work).where(_condition(load_defaults(db)))
    return set(db.scalars(query))
