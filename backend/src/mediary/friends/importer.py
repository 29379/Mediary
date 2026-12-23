"""Importing a friend's FRIENDS FILE (stage 41, README §9, ADR-0002).

`import_friends_file` stores a parsed (already validated, `reader.py`) file into the friend's
own `friend_*` tables: upsert by the friend's UUID + `updated_at` (an older row never
overwrites a newer one), then its TOMBSTONES delete that friend's rows only. The same install
UUID always lands in the same FRIEND. My own tables are only read (to link WORKS and reuse
covers), never written.
"""

import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from mediary.friends.format import FriendOwned, FriendsFile
from mediary.friends.models import (
    Friend,
    FriendEntryRow,
    FriendHofRow,
    FriendOwnedRow,
    FriendPeriodRow,
    FriendSessionRow,
    FriendWorkRow,
)
from mediary.imports.matching import find_same_work, fingerprint
from mediary.library.models import Work, WorkExternalId
from mediary.security.ids import valid_ids


class FriendNameTakenError(ValueError):
    pass


@dataclass
class FriendImportReport:
    friend_id: uuid.UUID
    friend_name: str
    created: bool
    added: dict[str, int] = field(default_factory=dict)
    updated: dict[str, int] = field(default_factory=dict)
    skipped_older: int = 0
    deleted: int = 0
    warnings: list[str] = field(default_factory=list)
    covers_reused: int = 0
    covers_to_fetch: list[uuid.UUID] = field(default_factory=list)

    def as_result(self) -> dict[str, Any]:
        return {
            "friend_id": str(self.friend_id),
            "friend_name": self.friend_name,
            "created": self.created,
            "added": self.added,
            "updated": self.updated,
            "skipped_older": self.skipped_older,
            "deleted": self.deleted,
            "covers_reused": self.covers_reused,
            "covers_to_fetch": len(self.covers_to_fetch),
            "warnings": self.warnings[:50],
        }


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _naive(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


def friend_for(db: Session, install_id: uuid.UUID, name: str | None) -> tuple[Friend, bool]:
    """The FRIEND of this install UUID, or a new one named `name`."""
    friend = db.scalar(select(Friend).where(Friend.install_id == install_id))
    if friend is not None:
        if name and name != friend.name:
            _check_name(db, name, friend.id)
            friend.name = name
        return friend, False
    wanted = (name or "Friend").strip() or "Friend"
    final, n = wanted, 2
    while db.scalar(select(Friend).where(Friend.name == final)) is not None:
        if name:
            raise FriendNameTakenError(f"a friend named {name!r} already exists")
        final, n = f"{wanted} {n}", n + 1
    friend = Friend(name=final, install_id=install_id)
    db.add(friend)
    db.flush()
    return friend, True


def _check_name(db: Session, name: str, own: uuid.UUID) -> None:
    clash = db.scalar(select(Friend).where(Friend.name == name))
    if clash is not None and clash.id != own:
        raise FriendNameTakenError(f"a friend named {name!r} already exists")


def _existing[T: FriendWorkRow | FriendEntryRow | FriendSessionRow | FriendOwnedRow | FriendHofRow](
    db: Session, model: type[T], friend_id: uuid.UUID
) -> dict[uuid.UUID, T]:
    rows = db.scalars(select(model).where(model.friend_id == friend_id))
    return {row.remote_id: row for row in rows}


def _upsert[T: FriendWorkRow | FriendEntryRow | FriendSessionRow | FriendOwnedRow | FriendHofRow](
    db: Session,
    report: FriendImportReport,
    section: str,
    model: type[T],
    existing: dict[uuid.UUID, T],
    friend_id: uuid.UUID,
    remote_id: uuid.UUID,
    updated_at: datetime,
    values: Mapping[str, Any],
) -> T:
    updated_at = _naive(updated_at)
    row = existing.get(remote_id)
    if row is None:
        row = model(friend_id=friend_id, remote_id=remote_id, remote_updated_at=updated_at)
        for key, value in values.items():
            setattr(row, key, value)
        db.add(row)
        existing[remote_id] = row
        report.added[section] = report.added.get(section, 0) + 1
    elif updated_at > row.remote_updated_at:
        for key, value in values.items():
            setattr(row, key, value)
        row.remote_updated_at = updated_at
        report.updated[section] = report.updated.get(section, 0) + 1
    else:
        report.skipped_older += 1
    return row


def _owned(
    db: Session,
    report: FriendImportReport,
    rows: Sequence[FriendOwned],
    kind: str,
    entries: Mapping[uuid.UUID, FriendEntryRow],
    existing: dict[uuid.UUID, FriendOwnedRow],
    friend_id: uuid.UUID,
) -> None:
    for line in rows:
        entry = entries.get(line.entry_id)
        if entry is None:
            report.warnings.append(f"{kind} {line.id}: its entry is not in the file; skipped")
            continue
        _upsert(
            db,
            report,
            "copies" if kind == "copy" else "want_lines",
            FriendOwnedRow,
            existing,
            friend_id,
            line.id,
            line.updated_at,
            {"entry_id": entry.id, "kind": kind, "platform": line.platform, "format": line.format},
        )


def _apply_tombstones(
    db: Session, friend_id: uuid.UUID, content: FriendsFile, report: FriendImportReport
) -> None:
    """Delete the friend's rows the TOMBSTONES name. Only `friend_id`'s rows are looked at,
    so a tombstone naming one of my rows (or another friend's) does nothing."""
    by_kind: dict[str, set[uuid.UUID]] = {}
    for stone in content.tombstones:
        by_kind.setdefault(stone.kind, set()).add(stone.id)
    targets: list[tuple[type[Any], set[uuid.UUID], dict[str, str] | None]] = [
        (FriendEntryRow, by_kind.get("entry", set()), None),
        (FriendSessionRow, by_kind.get("session", set()), None),
        (FriendOwnedRow, by_kind.get("copy", set()) | by_kind.get("want_line", set()), None),
        (
            FriendHofRow,
            by_kind.get("all_time", set()) | by_kind.get("period_favourite", set()),
            None,
        ),
    ]
    for model, ids, _ in targets:
        if not ids:
            continue
        rows = list(
            db.scalars(select(model).where(model.friend_id == friend_id, model.remote_id.in_(ids)))
        )
        for row in rows:
            if model is FriendEntryRow:
                work = db.get(FriendWorkRow, row.work_id)
                db.delete(row)
                if work is not None:
                    db.delete(work)
            else:
                db.delete(row)
        report.deleted += len(rows)
    db.flush()


def link_local_works(db: Session, friend_id: uuid.UUID | None = None) -> None:
    """Point every friend WORK (one friend's, or all) at my matching WORK: a shared external
    ID, else the same fingerprint (MEDIUM + normalised title + year)."""
    index = {
        (source, value): work_id
        for work_id, source, value in db.execute(
            select(WorkExternalId.work_id, WorkExternalId.source, WorkExternalId.value)
        )
    }
    prints: dict[str, uuid.UUID] = {}
    for work in db.execute(
        select(Work.id, Work.medium, Work.original_title, Work.release_date)
    ).all():
        year = work.release_date.year if work.release_date else None
        prints.setdefault(fingerprint(work.medium, work.original_title, year), work.id)
    query = select(FriendWorkRow)
    if friend_id is not None:
        query = query.where(FriendWorkRow.friend_id == friend_id)
    for row in db.scalars(query):
        year = row.release_date.year if row.release_date else None
        same = find_same_work(
            {str(k): str(v) for k, v in row.external_ids.items()},
            fingerprint(row.medium, row.original_title, year),
            index,
            prints,
        )
        row.local_work_id = same.work_id if same else None
    db.flush()


def import_friends_file(
    db: Session,
    content: FriendsFile,
    name: str | None = None,
    reuse_covers: Callable[[Session, uuid.UUID], tuple[int, list[uuid.UUID]]] | None = None,
) -> FriendImportReport:
    """Store `content` for its FRIEND (created on first import). The caller commits."""
    friend, created = friend_for(db, content.install_id, name)
    report = FriendImportReport(friend.id, friend.name, created)
    fid = friend.id

    works = _existing(db, FriendWorkRow, fid)
    for work in content.works:
        ids = valid_ids(work.external_ids, report.warnings.append)
        _upsert(
            db,
            report,
            "works",
            FriendWorkRow,
            works,
            fid,
            work.id,
            work.updated_at,
            {
                "medium": work.medium,
                "original_title": work.original_title,
                "polish_title": work.polish_title,
                "release_date": work.release_date,
                "release_precision": work.release_precision,
                "length": work.length,
                "external_ids": ids,
            },
        )
    db.flush()

    entries = _existing(db, FriendEntryRow, fid)
    taken_works = {e.work_id: e.remote_id for e in entries.values()}
    for entry in content.entries:
        work_row = works.get(entry.work_id)
        if work_row is None:
            report.warnings.append(f"entry {entry.id}: its work is not in the file; skipped")
            continue
        owner = taken_works.get(work_row.id)
        if owner is not None and owner != entry.id:
            report.warnings.append(f"entry {entry.id}: its work has another entry; skipped")
            continue
        taken_works[work_row.id] = entry.id
        _upsert(
            db,
            report,
            "entries",
            FriendEntryRow,
            entries,
            fid,
            entry.id,
            entry.updated_at,
            {"work_id": work_row.id, "priority": entry.priority},
        )
    db.flush()

    sessions = _existing(db, FriendSessionRow, fid)
    for session in content.sessions:
        entry_row = entries.get(session.entry_id)
        if entry_row is None:
            report.warnings.append(f"session {session.id}: its entry is not in the file; skipped")
            continue
        values = session.model_dump(exclude={"id", "entry_id", "updated_at"})
        values["entry_id"] = entry_row.id
        _upsert(
            db,
            report,
            "sessions",
            FriendSessionRow,
            sessions,
            fid,
            session.id,
            session.updated_at,
            values,
        )
    db.flush()

    owned = _existing(db, FriendOwnedRow, fid)
    _owned(db, report, content.copies, "copy", entries, owned, fid)
    _owned(db, report, content.want_lines, "want", entries, owned, fid)

    hof = _existing(db, FriendHofRow, fid)
    for item in content.all_time:
        entry_row = entries.get(item.entry_id)
        if entry_row is None:
            report.warnings.append(f"🏆 {item.id}: its entry is not in the file; skipped")
            continue
        _upsert(
            db,
            report,
            "all_time",
            FriendHofRow,
            hof,
            fid,
            item.id,
            item.updated_at,
            {
                "kind": "all_time",
                "medium": item.medium,
                "position": item.position,
                "entry_id": entry_row.id,
                "session_id": None,
                "period": None,
            },
        )
    for fav in content.period_favourites:
        session_row = sessions.get(fav.session_id)
        if session_row is None:
            report.warnings.append(f"❤️ {fav.id}: its session is not in the file; skipped")
            continue
        _upsert(
            db,
            report,
            "period_favourites",
            FriendHofRow,
            hof,
            fid,
            fav.id,
            fav.updated_at,
            {
                "kind": "period_favourite",
                "medium": fav.medium,
                "position": fav.position,
                "entry_id": None,
                "session_id": session_row.id,
                "period": fav.period,
            },
        )
    db.flush()

    _apply_tombstones(db, fid, content, report)

    exported = _naive(content.exported_at)
    if friend.last_exported_at is None or exported >= friend.last_exported_at:
        db.execute(delete(FriendPeriodRow).where(FriendPeriodRow.friend_id == fid))
        seen: set[str] = set()
        for period in content.periods:
            if period.name not in seen:
                seen.add(period.name)
                db.add(
                    FriendPeriodRow(
                        friend_id=fid,
                        name=period.name,
                        start_date=period.start_date,
                        end_date=period.end_date,
                    )
                )
        friend.last_exported_at = exported
    friend.last_import_at = _now()
    db.flush()

    link_local_works(db, fid)
    if reuse_covers is not None:
        report.covers_reused, report.covers_to_fetch = reuse_covers(db, fid)
    return report
