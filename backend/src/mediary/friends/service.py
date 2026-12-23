"""FRIENDS service (stage 41): run an import job, list and remove friends."""

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from mediary.config import Settings
from mediary.covers.pipeline import open_pipeline
from mediary.covers.storage import CoverStore
from mediary.friends.covers import fetch_friend_covers, remove_friend, reuse_local_covers
from mediary.friends.importer import import_friends_file
from mediary.friends.models import Friend, FriendEntryRow, FriendWorkRow
from mediary.friends.reader import read_friends_file
from mediary.jobs import JobContext
from mediary.library.enums import Medium


class FriendNotFoundError(LookupError):
    pass


@dataclass(frozen=True)
class FriendSummary:
    friend: Friend
    entries: dict[Medium, int]


def default_name(path: Path) -> str:
    """ "anna.mediary.json.gz" → "anna" (the README's `name.mediary.json.gz`)."""
    name = path.name
    for suffix in (".gz", ".json", ".mediary"):
        name = name.removesuffix(suffix)
    return name[:60] or "Friend"


def run_friend_import(
    sessions: sessionmaker[Session],
    settings: Settings,
    path: Path,
    name: str | None,
    context: JobContext | None = None,
    fetch_covers: bool = True,
) -> dict[str, Any]:
    """The import job: read and validate the file (FriendsFileError fails the job before any
    write), store it in one transaction, then fetch the covers no local one could give."""
    content = read_friends_file(path)
    with sessions.begin() as db:
        report = import_friends_file(
            db, content, name or default_name(path), reuse_covers=reuse_local_covers
        )
    result = report.as_result()
    if fetch_covers and report.covers_to_fetch:
        with open_pipeline(sessions, settings) as pipeline:
            fetched, warnings = fetch_friend_covers(
                sessions,
                pipeline,
                report.covers_to_fetch,
                context.report if context is not None else None,
            )
        result["covers_fetched"] = fetched
        result["warnings"] = [*result["warnings"], *warnings][:50]
    return result


def list_friends(db: Session) -> list[FriendSummary]:
    friends = list(db.scalars(select(Friend).order_by(Friend.name)))
    counts: dict[uuid.UUID, dict[Medium, int]] = {}
    for friend_id, medium, n in db.execute(
        select(FriendEntryRow.friend_id, FriendWorkRow.medium, func.count())
        .join(FriendWorkRow, FriendWorkRow.id == FriendEntryRow.work_id)
        .group_by(FriendEntryRow.friend_id, FriendWorkRow.medium)
    ):
        counts.setdefault(friend_id, {})[medium] = n
    return [FriendSummary(f, counts.get(f.id, {})) for f in friends]


def get_friend(db: Session, friend_id: uuid.UUID) -> Friend:
    friend = db.get(Friend, friend_id)
    if friend is None:
        raise FriendNotFoundError("friend not found")
    return friend


def delete_friend(db: Session, data_dir: Path, friend: Friend) -> int:
    return remove_friend(db, CoverStore.for_data_dir(data_dir), friend)
