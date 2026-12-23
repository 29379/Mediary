"""A friend's read-only, simplified library (stage 42): one row per ENTRY of a MEDIUM with
STATUS, ratings, PRIORITY, COPIES, WANT lines and HALL OF FAME marks, plus my ENTRY of the
same WORK when I have one."""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from mediary.friends.compare import FriendWorkView, friend_views
from mediary.friends.models import FriendEntryRow, FriendHofRow, FriendOwnedRow, FriendSessionRow
from mediary.library.enums import CopyFormat, Medium, Status

STATUS_ORDER = (
    Status.IN_PROGRESS,
    Status.PAUSED,
    Status.BACKLOG,
    Status.FINISHED,
    Status.DROPPED,
)


@dataclass(frozen=True)
class Owned:
    platform: str
    format: CopyFormat | None


@dataclass(frozen=True)
class FriendRow:
    view: FriendWorkView
    status: Status
    priority: int | None
    copies: tuple[Owned, ...]
    want_lines: tuple[Owned, ...]
    all_time: bool
    period_favourite: bool
    sessions: int


def friend_library(db: Session, friend_id: uuid.UUID, medium: Medium) -> list[FriendRow]:
    views = friend_views(db, friend_id, medium)
    entry_ids = [v.theirs.entry_id for v in views]
    entries = {
        e.id: e for e in db.scalars(select(FriendEntryRow).where(FriendEntryRow.id.in_(entry_ids)))
    }
    latest: dict[uuid.UUID, FriendSessionRow] = {}
    counts: dict[uuid.UUID, int] = {}
    for s in db.scalars(select(FriendSessionRow).where(FriendSessionRow.entry_id.in_(entry_ids))):
        counts[s.entry_id] = counts.get(s.entry_id, 0) + 1
        if s.entry_id not in latest or s.sequence > latest[s.entry_id].sequence:
            latest[s.entry_id] = s
    owned: dict[uuid.UUID, list[FriendOwnedRow]] = {}
    for o in db.scalars(select(FriendOwnedRow).where(FriendOwnedRow.entry_id.in_(entry_ids))):
        owned.setdefault(o.entry_id, []).append(o)
    hof = list(db.scalars(select(FriendHofRow).where(FriendHofRow.friend_id == friend_id)))
    all_time = {h.entry_id for h in hof if h.kind == "all_time"}
    fav_sessions = {h.session_id for h in hof if h.kind == "period_favourite"}
    fav_entries = {
        s.entry_id
        for s in db.scalars(select(FriendSessionRow).where(FriendSessionRow.id.in_(fav_sessions)))
    }
    rows = []
    for view in views:
        eid = view.theirs.entry_id
        session = latest.get(eid)
        lines = sorted(owned.get(eid, []), key=lambda o: o.platform)
        rows.append(
            FriendRow(
                view=view,
                status=session.status if session else Status.BACKLOG,
                priority=entries[eid].priority if eid in entries else None,
                copies=tuple(Owned(o.platform, o.format) for o in lines if o.kind == "copy"),
                want_lines=tuple(Owned(o.platform, o.format) for o in lines if o.kind == "want"),
                all_time=eid in all_time,
                period_favourite=eid in fav_entries,
                sessions=counts.get(eid, 0),
            )
        )
    return sorted(rows, key=lambda r: (STATUS_ORDER.index(r.status), r.view.title.casefold()))
