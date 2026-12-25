"""Merge a duplicate ENTRY into another (K.10): everything the duplicate holds moves to the
entry that is kept, then the duplicate and its WORK are deleted.

- SESSIONS move with everything on them (ratings, IMPORTED SCORES, notes, import links,
  ❤️ favourites). The kept entry's sessions come first, then the duplicate's, in their own
  order. An untouched Backlog session (the one every new entry starts with) is dropped, as long
  as one session is left.
- WORK: external IDs move unless the kept WORK already has one from that source; empty fields
  (Polish title, release date, LENGTH, details) are filled from the duplicate.
- ENTRY: PRIORITY, WANT and the PIN are the kept entry's, else the duplicate's; TAGS are
  joined; CUSTOM FIELDS are joined with the kept entry's values winning. COPIES move unless
  the kept entry has the same platform and format.
- COVERS move only when the kept entry has no current cover. The 🏆 place, tier-list tiles
  and side-dataset links move unless the kept entry already has its own.
- IMPORT REVIEW items that name the duplicate's WORK (a decision's or a candidate's
  `work_id`) name the kept WORK instead, so a later import run doesn't look for a deleted
  WORK (K.16).
"""

import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import String, cast, exists, or_, select
from sqlalchemy.orm import Session

from mediary.covers.models import Cover
from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.hall_of_fame.service import renumber_all_time, renumber_period
from mediary.imports.links import ImportLink
from mediary.imports.review import ImportReviewItem
from mediary.library import locks, protection
from mediary.library.enums import DatePrecision, Status
from mediary.library.models import Entry, EntrySession, WorkExternalId
from mediary.library.service import delete_entry
from mediary.side_datasets.models import SideSubject
from mediary.tierlists.models import Placement


class MergeError(ValueError):
    pass


@dataclass
class MergeReport:
    """What moved, and what was kept from the kept entry instead (for the UI to show)."""

    moved: dict[str, int] = field(default_factory=dict)
    kept: list[str] = field(default_factory=list)

    def count(self, name: str, amount: int = 1) -> None:
        if amount:
            self.moved[name] = self.moved.get(name, 0) + amount


def _untouched(db: Session, session: EntrySession) -> bool:
    """The Backlog session a new entry starts with, never edited."""
    has_link = db.scalar(select(exists().where(ImportLink.session_id == session.id)))
    is_favourite = db.scalar(select(exists().where(PeriodFavourite.session_id == session.id)))
    return (
        session.status is Status.BACKLOG
        and session.start_precision is DatePrecision.UNKNOWN
        and session.finish_precision is DatePrecision.UNKNOWN
        and session.period_id is None
        and session.quality is None
        and session.enjoyment is None
        and session.progress is None
        and not session.note
        and session.platform_id is None
        and not session.imported_scores
        and not has_link
        and not is_favourite
    )


def _merge_work(db: Session, source: Entry, target: Entry, report: MergeReport) -> None:
    kept, gone = target.work, source.work
    have = {external.source: external.value for external in kept.external_ids}
    moving: list[tuple[str, str]] = []
    for external in list(gone.external_ids):
        if external.source not in have:
            moving.append((external.source, external.value))
        elif have[external.source] != external.value:
            report.kept.append(f"{external.source} ID {have[external.source]}")
        gone.external_ids.remove(external)
    db.flush()  # the unique (source, value) pairs are free now
    kept.external_ids.extend(WorkExternalId(source=s, value=v) for s, v in moving)
    report.count("external IDs", len(moving))
    if protection.is_protected(target, protection.load_defaults(db)):
        # A PROTECTED kept entry (stage 48, ADR-0023) keeps every value it has: no gap filling.
        report.kept.append("every field of the protected entry")
        return
    # The kept WORK's locked fields stay as the user edited them (`mediary.library.locks`).
    if kept.polish_title is None and gone.polish_title is not None:
        locks.write(kept, "polish_title", gone.polish_title)
    if kept.release_precision is DatePrecision.UNKNOWN and gone.release_date is not None:
        locks.write(kept, "release_date", (gone.release_date, gone.release_precision))
    if kept.length is None and gone.length is not None:
        locks.write(kept, "length", gone.length)
    kept.details = {**locks.public_details(gone.details), **kept.details}


def _merge_entry_fields(
    source: Entry, target: Entry, report: MergeReport, *, protected: bool = False
) -> None:
    if target.priority is None and not protected:
        target.priority = source.priority
    if target.pin_position is None and not protected:
        target.pin_position = source.pin_position
    names = {tag.name for tag in target.tags}
    new_tags = [tag for tag in source.tags if tag.name not in names]
    target.tags.extend(new_tags)
    report.count("tags", len(new_tags))
    if not protected:
        target.custom_fields = {**source.custom_fields, **target.custom_fields}
    owned = {(copy.platform_id, copy.format) for copy in target.copies}
    for copy in list(source.copies):
        if (copy.platform_id, copy.format) not in owned:
            copy.entry = target
            owned.add((copy.platform_id, copy.format))
            report.count("copies")
    wanted = {(line.platform_id, line.format) for line in target.want_lines}
    for line in list(source.want_lines):
        if (line.platform_id, line.format) not in wanted:
            line.entry = target
            wanted.add((line.platform_id, line.format))
            report.count("want lines")


def _merge_sessions(db: Session, source: Entry, target: Entry, report: MergeReport) -> None:
    ordered = [*sorted(target.sessions, key=lambda s: s.sequence)]
    ordered += sorted(source.sessions, key=lambda s: s.sequence)
    keep = [s for s in ordered if not _untouched(db, s)] or ordered[-1:]
    for session in ordered:
        if session not in keep:
            session.entry.sessions.remove(session)
    db.flush()
    # Move, then number them 0..n-1; temporary numbers avoid the (entry, sequence) clash.
    for offset, session in enumerate(keep):
        session.sequence = 1_000_000 + offset
        if session.entry is not target:
            session.entry = target
            report.count("sessions")
    db.flush()
    for sequence, session in enumerate(keep):
        session.sequence = sequence
    db.flush()


def _dedupe_favourites(db: Session, target: Entry) -> None:
    """One ❤️ per PERIOD: the kept entry's own favourite wins (the lower position)."""
    session_ids = [session.id for session in target.sessions]
    favourites = db.scalars(
        select(PeriodFavourite)
        .where(PeriodFavourite.session_id.in_(session_ids))
        .order_by(PeriodFavourite.position)
    ).all()
    seen: set[uuid.UUID] = set()
    touched: set[uuid.UUID] = set()
    for favourite in favourites:
        if favourite.period_id in seen:
            db.delete(favourite)
            touched.add(favourite.period_id)
        seen.add(favourite.period_id)
    db.flush()
    for period_id in touched:
        renumber_period(db, period_id, target.work.medium)


def _move_rows(db: Session, source: Entry, target: Entry, report: MergeReport) -> None:
    if not db.scalar(select(exists().where(Cover.entry_id == target.id, Cover.current))):
        moved = db.scalars(select(Cover).where(Cover.entry_id == source.id)).all()
        for cover in moved:
            cover.entry_id = target.id
        report.count("covers", len(moved))
    all_time = db.scalar(select(AllTimeItem).where(AllTimeItem.entry_id == source.id))
    if all_time is not None:
        if db.scalar(select(exists().where(AllTimeItem.entry_id == target.id))):
            report.kept.append("🏆 place")
        else:
            all_time.entry_id = target.id
            report.count("🏆 place")
    placed = set(db.scalars(select(Placement.tier_list_id).where(Placement.entry_id == target.id)))
    for placement in db.scalars(select(Placement).where(Placement.entry_id == source.id)):
        if placement.tier_list_id in placed:
            report.kept.append("a tier-list tile")
        else:
            placement.entry_id = target.id
            report.count("tier-list tiles")
    for subject in db.scalars(select(SideSubject).where(SideSubject.entry_id == source.id)):
        subject.entry_id = target.id
        report.count("side-dataset links")
    db.flush()


def _renamed(value: Any, gone: str, kept: str) -> Any:
    """`value` (review JSON) with every `work_id` / `source_id` equal to `gone` set to `kept`."""
    if isinstance(value, dict):
        return {
            key: kept
            if key in ("work_id", "source_id") and item == gone
            else _renamed(item, gone, kept)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_renamed(item, gone, kept) for item in value]
    return value


def _repoint_review_items(db: Session, gone: uuid.UUID, kept: uuid.UUID) -> None:
    pattern = f"%{gone}%"
    items = db.scalars(
        select(ImportReviewItem).where(
            or_(
                cast(ImportReviewItem.choice, String).like(pattern),
                cast(ImportReviewItem.candidates, String).like(pattern),
            )
        )
    )
    for item in items:
        item.choice = _renamed(item.choice, str(gone), str(kept))
        item.candidates = _renamed(item.candidates, str(gone), str(kept))


def merge_entries(db: Session, source: Entry, target: Entry) -> MergeReport:
    """Fold `source` (the duplicate) into `target` and delete `source` with its WORK."""
    if source.id == target.id:
        raise MergeError("an entry can't be merged into itself")
    if source.work.medium is not target.work.medium:
        raise MergeError("both entries must be the same medium")
    report = MergeReport()
    _merge_work(db, source, target, report)
    protected = protection.is_protected(target, protection.load_defaults(db))
    _merge_entry_fields(source, target, report, protected=protected)
    _merge_sessions(db, source, target, report)
    _dedupe_favourites(db, target)
    _move_rows(db, source, target, report)
    _repoint_review_items(db, source.work.id, target.work.id)
    db.refresh(source)  # what is left on it goes with it
    delete_entry(db, source)
    renumber_all_time(db, target.work.medium)
    db.flush()
    return report
