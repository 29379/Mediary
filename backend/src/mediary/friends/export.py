"""The FRIENDS FILE export (stage 40, README §9, ADR-0013, ADR-0019).

Built field by field into `mediary.friends.format` models (the allow-list), never by copying
rows and removing private ones. Hidden ENTRIES ("Hide from friends") are left out and sent as
an `entry` TOMBSTONE; un-hiding one sends it again. Every logged deletion (`Tombstone`) is
sent each time: the file is a full snapshot, so a friend can import any newer file. Deletions
older than `[export] tombstone_days` (friends.toml) are pruned at each export (K.32).
"""

import gzip
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload, selectinload

from mediary.export.files import FileKind, StoredFile, describe
from mediary.friends.format import (
    FriendAllTime,
    FriendEntry,
    FriendFavourite,
    FriendOwned,
    FriendPeriod,
    FriendSession,
    FriendsFile,
    FriendTombstone,
    FriendWork,
    TombstoneKind,
)
from mediary.friends.install import install_id
from mediary.friends.models import Tombstone
from mediary.friends.settings import load_friends_settings
from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.library.models import Copy, Entry, EntrySession, Period, WantLine, Work

FRIENDS_FILES = FileKind(prefix="mediary-friends-", suffix=".mediary.json.gz")


@dataclass(frozen=True)
class FriendsExport:
    file: StoredFile
    path: Path
    counts: dict[str, int]


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def build_friends_file(db: Session, now: datetime | None = None) -> FriendsFile:
    """The FRIENDS FILE content for this library (main MEDIUMS: every MEDIUM is one)."""
    entries = list(
        db.scalars(
            select(Entry).options(
                joinedload(Entry.work).selectinload(Work.external_ids),
                selectinload(Entry.sessions).joinedload(EntrySession.period),
                selectinload(Entry.copies).joinedload(Copy.platform),
                selectinload(Entry.want_lines).joinedload(WantLine.platform),
            )
        ).unique()
    )
    shown = [e for e in entries if not e.hidden_from_friends]
    shown_ids = {e.id for e in shown}
    session_ids = {s.id for e in shown for s in e.sessions}

    works = [
        FriendWork(
            id=e.work.id,
            medium=e.work.medium,
            original_title=e.work.original_title,
            polish_title=e.work.polish_title,
            release_date=e.work.release_date,
            release_precision=e.work.release_precision,
            length=e.work.length,
            external_ids={i.source: i.value for i in e.work.external_ids},
            updated_at=e.work.updated_at,
        )
        for e in shown
    ]
    friend_entries = [
        FriendEntry(id=e.id, work_id=e.work_id, priority=e.priority, updated_at=e.updated_at)
        for e in shown
    ]
    sessions = [
        FriendSession(
            id=s.id,
            entry_id=e.id,
            sequence=s.sequence,
            status=s.status,
            start_date=s.start_date,
            start_precision=s.start_precision,
            finish_date=s.finish_date,
            finish_precision=s.finish_precision,
            period=s.period.name if s.period is not None else None,
            quality=s.quality,
            enjoyment=s.enjoyment,
            unsplit=s.unsplit,
            updated_at=s.updated_at,
        )
        for e in shown
        for s in e.sessions
    ]
    copies = [
        FriendOwned(
            id=c.id,
            entry_id=e.id,
            platform=c.platform.name,
            format=c.format,
            updated_at=c.updated_at,
        )
        for e in shown
        for c in e.copies
    ]
    want_lines = [
        FriendOwned(
            id=w.id,
            entry_id=e.id,
            platform=w.platform.name,
            format=w.format,
            updated_at=w.updated_at,
        )
        for e in shown
        for w in e.want_lines
    ]
    all_time = [
        FriendAllTime(
            id=a.id,
            entry_id=a.entry_id,
            medium=a.medium,
            position=a.position,
            updated_at=a.updated_at,
        )
        for a in db.scalars(select(AllTimeItem))
        if a.entry_id in shown_ids
    ]
    favourites = [
        FriendFavourite(
            id=f.id,
            session_id=f.session_id,
            period=f.period.name,
            medium=f.medium,
            position=f.position,
            updated_at=f.updated_at,
        )
        for f in db.scalars(select(PeriodFavourite).options(joinedload(PeriodFavourite.period)))
        if f.session_id in session_ids
    ]
    periods = [
        FriendPeriod(name=p.name, start_date=p.start_date, end_date=p.end_date)
        for p in db.scalars(select(Period).order_by(Period.name))
    ]
    tombstones = [
        FriendTombstone(kind=_kind(t.kind), id=t.entity_id, deleted_at=t.deleted_at)
        for t in db.scalars(select(Tombstone).order_by(Tombstone.deleted_at))
    ] + [
        FriendTombstone(kind="entry", id=e.id, deleted_at=e.updated_at)
        for e in entries
        if e.hidden_from_friends
    ]
    return FriendsFile(
        install_id=install_id(db),
        exported_at=now or _now(),
        periods=periods,
        works=works,
        entries=friend_entries,
        sessions=sessions,
        copies=copies,
        want_lines=want_lines,
        all_time=all_time,
        period_favourites=favourites,
        tombstones=tombstones,
    )


def _kind(kind: str) -> TombstoneKind:
    match kind:
        case "entry" | "session" | "copy" | "want_line" | "all_time" | "period_favourite":
            return kind
    raise ValueError(f"unknown tombstone kind {kind!r}")  # pragma: no cover - trigger data


def friends_dir(data_dir: Path) -> Path:
    return data_dir / "exports"


def counts_of(content: FriendsFile) -> dict[str, int]:
    return {
        "works": len(content.works),
        "entries": len(content.entries),
        "sessions": len(content.sessions),
        "copies": len(content.copies),
        "want_lines": len(content.want_lines),
        "all_time": len(content.all_time),
        "period_favourites": len(content.period_favourites),
        "tombstones": len(content.tombstones),
    }


def prune_tombstones(db: Session, now: datetime, days: int) -> int:
    """Delete logged deletions older than `days` (K.32); returns how many went."""
    cutoff = now - timedelta(days=days)
    result = db.execute(delete(Tombstone).where(Tombstone.deleted_at < cutoff))
    return int(getattr(result, "rowcount", 0) or 0)


def write_friends_file(db: Session, data_dir: Path, keep: int) -> FriendsExport:
    """Write `data/exports/mediary-friends-<time>.mediary.json.gz`; older ones beyond `keep`
    are deleted, and so are logged deletions older than `tombstone_days`. The caller commits
    (the install UUID may be new)."""
    now = _now()
    prune_tombstones(db, now, load_friends_settings().export.tombstone_days)
    content = build_friends_file(db, now)
    folder = friends_dir(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    path = FRIENDS_FILES.new_path(folder, now)
    data = content.model_dump_json().encode("utf-8")
    with gzip.open(path, "wb") as handle:
        handle.write(data)
    FRIENDS_FILES.prune(folder, keep)
    return FriendsExport(file=describe(path), path=path, counts=counts_of(content))


def find_friends_file(data_dir: Path, name: str) -> Path | None:
    return FRIENDS_FILES.find(friends_dir(data_dir), name)


def list_friends_files(data_dir: Path) -> list[StoredFile]:
    return FRIENDS_FILES.list(friends_dir(data_dir))
