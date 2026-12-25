"""Database operations on the ALL-TIME LIST and PERIOD FAVOURITES (README §5).

The cap checks are the pure rules in `mediary.hall_of_fame.rules`. Callers commit; functions
only flush.
"""

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import distinct, func, or_, select
from sqlalchemy.orm import Session, selectinload

from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.hall_of_fame.rules import (
    add_period_favourite,
    add_to_all_time,
    ensure_played,
    is_over_cap,
    remove_and_renumber,
)
from mediary.library.enums import Medium, Status
from mediary.library.models import Entry, EntrySession, Period, Work


class NotInListError(LookupError):
    """The entry or session to remove is not on the list."""


class TrimError(ValueError):
    """A trim must leave the list within its cap."""


def all_time_items(db: Session, medium: Medium) -> list[AllTimeItem]:
    return list(
        db.scalars(
            select(AllTimeItem)
            .where(AllTimeItem.medium == medium)
            .order_by(AllTimeItem.position)
            .options(selectinload(AllTimeItem.entry).selectinload(Entry.work))
        )
    )


def period_items(
    db: Session, medium: Medium, period_id: uuid.UUID | None = None
) -> list[PeriodFavourite]:
    """A MEDIUM's PERIOD FAVOURITES: of one PERIOD, or of all of them (by period, position)."""
    query = (
        select(PeriodFavourite)
        .where(PeriodFavourite.medium == medium)
        .order_by(PeriodFavourite.period_id, PeriodFavourite.position)
        .options(
            selectinload(PeriodFavourite.period),
            selectinload(PeriodFavourite.session)
            .selectinload(EntrySession.entry)
            .selectinload(Entry.work),
        )
    )
    if period_id is not None:
        query = query.where(PeriodFavourite.period_id == period_id)
    return list(db.scalars(query))


def played_counts(db: Session, medium: Medium) -> Mapping[uuid.UUID, int]:
    """n per PERIOD for the ❤️ cap (ADR-0020): the distinct ENTRIES of the MEDIUM with a played
    (not Backlog) SESSION in it. Dropped counts; replays in one PERIOD count once. One query."""
    rows = db.execute(
        select(EntrySession.period_id, func.count(distinct(EntrySession.entry_id)))
        .join(Entry, Entry.id == EntrySession.entry_id)
        .join(Work, Work.id == Entry.work_id)
        .where(
            Work.medium == medium,
            EntrySession.status != Status.BACKLOG,
            EntrySession.period_id.is_not(None),
        )
        .group_by(EntrySession.period_id)
    )
    return {period_id: count for period_id, count in rows if period_id is not None}


def played_count(db: Session, medium: Medium, period_id: uuid.UUID) -> int:
    """n of one PERIOD (see `played_counts`)."""
    return played_counts(db, medium).get(period_id, 0)


def renumber_all_time(db: Session, medium: Medium) -> None:
    for position, item in enumerate(all_time_items(db, medium)):
        item.position = position


def renumber_period(db: Session, period_id: uuid.UUID, medium: Medium) -> None:
    for position, item in enumerate(period_items(db, medium, period_id)):
        item.position = position


def _remove[T: (AllTimeItem, PeriodFavourite)](
    db: Session, items: Sequence[T], removed: T
) -> list[T]:
    db.delete(removed)
    return remove_and_renumber(items, removed)


def add_all_time(
    db: Session, entry: Entry, cap: int, *, replace: uuid.UUID | None = None
) -> AllTimeItem:
    """Add `entry` to its MEDIUM's ALL-TIME LIST, first removing the `replace` entry if given.

    Raises `ListFullError` (with the items to choose from) or `OverCapError`.
    """
    items = all_time_items(db, entry.work.medium)
    if replace is not None and not any(item.entry_id == entry.id for item in items):
        removed = next((item for item in items if item.entry_id == replace), None)
        if removed is None:
            raise NotInListError("the entry to replace is not on the list")
        items = _remove(db, items, removed)
        db.flush()
    item = add_to_all_time(items, entry, cap)
    db.add(item)
    db.flush()
    return item


def remove_all_time(db: Session, entry: Entry) -> None:
    items = all_time_items(db, entry.work.medium)
    removed = next((item for item in items if item.entry_id == entry.id), None)
    if removed is None:
        raise NotInListError("the entry is not on the all-time list")
    _remove(db, items, removed)
    db.flush()


def add_favourite(
    db: Session,
    session: EntrySession,
    period: Period,
    cap: int,
    *,
    replace: uuid.UUID | None = None,
) -> PeriodFavourite:
    """Add `session` to the PERIOD's favourites, first removing the `replace` session if given.
    A Backlog session is refused (NotPlayedError); imports use the rules directly."""
    ensure_played(session)
    medium = session.entry.work.medium
    items = period_items(db, medium, period.id)
    # A session already on the list, or one whose ENTRY is (the ❤️ moves), needs no slot.
    on_list = any(item.session.entry_id == session.entry_id for item in items)
    if replace is not None and not on_list:
        removed = next((item for item in items if item.session_id == replace), None)
        if removed is None:
            raise NotInListError("the session to replace is not among the favourites")
        items = _remove(db, items, removed)
        db.flush()
    item = add_period_favourite(items, period, session, cap)
    db.add(item)
    db.flush()
    return item


def remove_favourite(
    db: Session, medium: Medium, period_id: uuid.UUID, session_id: uuid.UUID
) -> None:
    items = period_items(db, medium, period_id)
    removed = next((item for item in items if item.session_id == session_id), None)
    if removed is None:
        raise NotInListError("the session is not among the period's favourites")
    _remove(db, items, removed)
    db.flush()


def _trim[T: (AllTimeItem, PeriodFavourite)](
    db: Session, items: list[T], removed: list[T], cap: int
) -> None:
    if is_over_cap(len(items) - len(removed), cap):
        raise TrimError(f"remove at least {len(items) - cap} items to get within the cap of {cap}")
    for item in removed:
        items = _remove(db, items, item)
    db.flush()


def trim_all_time(db: Session, medium: Medium, entry_ids: Sequence[uuid.UUID], cap: int) -> None:
    """Remove several entries at once so an OVER CAP list gets back within its cap."""
    items = all_time_items(db, medium)
    removed = [item for item in items if item.entry_id in set(entry_ids)]
    if len(removed) != len(set(entry_ids)):
        raise NotInListError("some entries are not on the all-time list")
    _trim(db, items, removed, cap)


def trim_period(
    db: Session,
    medium: Medium,
    period_id: uuid.UUID,
    session_ids: Sequence[uuid.UUID],
    cap: int,
) -> None:
    items = period_items(db, medium, period_id)
    removed = [item for item in items if item.session_id in set(session_ids)]
    if len(removed) != len(set(session_ids)):
        raise NotInListError("some sessions are not among the period's favourites")
    _trim(db, items, removed, cap)


@dataclass(frozen=True)
class Reconciled:
    """What `reconcile_period_favourites` did; `touched` = the (PERIOD, MEDIUM) lists changed."""

    moved: int = 0
    removed: int = 0
    touched: frozenset[tuple[uuid.UUID, Medium]] = frozenset()


def _entry_has_favourite(db: Session, entry_id: uuid.UUID, period_id: uuid.UUID) -> bool:
    return (
        db.scalar(
            select(PeriodFavourite.id)
            .join(EntrySession, EntrySession.id == PeriodFavourite.session_id)
            .where(EntrySession.entry_id == entry_id, PeriodFavourite.period_id == period_id)
            .limit(1)
        )
        is not None
    )


def _list_length(db: Session, medium: Medium, period_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(PeriodFavourite)
            .where(PeriodFavourite.medium == medium, PeriodFavourite.period_id == period_id)
        )
        or 0
    )


def reconcile_period_favourites(
    db: Session, session_ids: Collection[uuid.UUID] | None = None
) -> Reconciled:
    """A ❤️ follows its SESSION's PERIOD (ADR-0025, stage 49). For every ❤️ row whose SESSION is
    now in another PERIOD: a 🏆 ENTRY's row moves to the end of the new PERIOD's list (over its
    cap allowed: the list is then OVER CAP), unless the ENTRY already has a ❤️ there; every
    other row is deleted. Touched lists are renumbered.

    With `session_ids` (the sessions an edit changed) a session left with no PERIOD (back in
    Backlog) loses its ❤️ too. The sweep without them (importers, after a run) leaves such
    rows alone: an imported Backlog row's ❤️ names its sheet's PERIOD (stage 30).

    Every code path that changes an existing SESSION's PERIOD calls this before committing."""
    db.flush()
    moved_away = EntrySession.period_id != PeriodFavourite.period_id
    query = (
        select(PeriodFavourite)
        .join(EntrySession, EntrySession.id == PeriodFavourite.session_id)
        .order_by(PeriodFavourite.period_id, PeriodFavourite.position)
        .options(selectinload(PeriodFavourite.session).selectinload(EntrySession.period))
    )
    if session_ids is None:
        query = query.where(EntrySession.period_id.is_not(None), moved_away)
    else:
        query = query.where(
            PeriodFavourite.session_id.in_(list(session_ids)),
            or_(EntrySession.period_id.is_(None), moved_away),
        )
    stray = list(db.scalars(query))
    if not stray:
        return Reconciled()
    all_time = set(db.scalars(select(AllTimeItem.entry_id)))
    touched: set[tuple[uuid.UUID, Medium]] = set()
    moved = removed = 0
    for favourite in stray:
        session = favourite.session
        touched.add((favourite.period_id, favourite.medium))
        new = session.period
        if (
            new is not None
            and session.entry_id in all_time
            and not _entry_has_favourite(db, session.entry_id, new.id)
        ):
            favourite.position = _list_length(db, favourite.medium, new.id)
            favourite.period = new
            touched.add((new.id, favourite.medium))
            moved += 1
        else:
            db.delete(favourite)
            removed += 1
        db.flush()
    for period_id, medium in touched:
        renumber_period(db, period_id, medium)
    db.flush()
    return Reconciled(moved=moved, removed=removed, touched=frozenset(touched))
