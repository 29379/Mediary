"""Covers of friends' WORKS (stage 41, README §8 Friends).

A friend's WORK reuses a local COVER first, with no request: my current COVER of the WORK it
matched, else the cover another friend's WORK with a shared external ID already has. Only the
rest is fetched, by a job, through the normal pipeline (validated external IDs, allowlisted
hosts, per-host rate limits); the file never supplies a URL. Removing a FRIEND deletes the
cover files nothing else uses.
"""

import uuid
from collections.abc import Callable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from mediary.covers.models import Cover
from mediary.covers.pipeline import CoverPipeline
from mediary.covers.service import store_unattached, used_cover_files
from mediary.covers.storage import CoverStore, CoverStoreError
from mediary.friends.models import Friend, FriendWorkRow
from mediary.friends.settings import load_friends_settings
from mediary.library.models import Entry


def reuse_local_covers(db: Session, friend_id: uuid.UUID) -> tuple[int, list[uuid.UUID]]:
    """Give the friend's WORKS without a cover a local one; returns (reused, still missing).
    Reads the database only (no HTTP)."""
    missing = list(
        db.scalars(
            select(FriendWorkRow).where(
                FriendWorkRow.friend_id == friend_id, FriendWorkRow.cover_key.is_(None)
            )
        )
    )
    if not missing:
        return 0, []
    mine = {
        work_id: (original, key)
        for work_id, original, key in db.execute(
            select(Entry.work_id, Cover.original_file, Cover.derivative_key)
            .join(Cover, Cover.entry_id == Entry.id)
            .where(Cover.current.is_(True), Cover.rejected.is_(False))
        )
        if key is not None
    }
    by_id: dict[tuple[str, str], tuple[str, str]] = {}
    for row in db.scalars(
        select(FriendWorkRow).where(
            FriendWorkRow.cover_key.is_not(None), FriendWorkRow.friend_id != friend_id
        )
    ):
        if row.cover_original and row.cover_key:
            for pair in row.external_ids.items():
                by_id.setdefault((str(pair[0]), str(pair[1])), (row.cover_original, row.cover_key))
    reused, still = 0, []
    for row in missing:
        found = mine.get(row.local_work_id) if row.local_work_id else None
        if found is None:
            found = next(
                (
                    by_id[(str(k), str(v))]
                    for k, v in row.external_ids.items()
                    if (str(k), str(v)) in by_id
                ),
                None,
            )
        if found is None:
            if row.external_ids:
                still.append(row.id)
            continue
        row.cover_original, row.cover_key = found
        reused += 1
    db.flush()
    return reused, still


def fetch_friend_covers(
    sessions: sessionmaker[Session],
    pipeline: CoverPipeline,
    work_ids: list[uuid.UUID],
    progress: Callable[[float, str | None], None] | None = None,
) -> tuple[int, list[str]]:
    """Download covers for friends' WORKS (at most `max_fetches_per_import`), one by one through
    the rate-limited pipeline; network work runs outside DB transactions."""
    limit = load_friends_settings().covers.max_fetches_per_import
    todo = work_ids[:limit]
    fetched, warnings = 0, []
    for done, work_id in enumerate(todo):
        with sessions() as db:
            row = db.get(FriendWorkRow, work_id)
            if row is None or row.cover_key is not None:
                continue
            medium, title = row.medium, row.original_title
            ids = {str(k): str(v) for k, v in row.external_ids.items()}
        got = pipeline.first_image(medium, title, ids)
        if got is not None:
            _candidate, data, more = got
            warnings += more
            try:
                original, key = store_unattached(pipeline.store, data, medium, pipeline.settings)
            except CoverStoreError as error:
                warnings.append(f"unusable image: {error}")
            else:
                with sessions.begin() as db:
                    row = db.get(FriendWorkRow, work_id)
                    if row is not None:
                        row.cover_original, row.cover_key = original, key
                        fetched += 1
        if progress is not None:
            progress((done + 1) / len(todo), title)
    if len(work_ids) > limit:
        warnings.append(f"{len(work_ids) - limit} covers left for the next import")
    return fetched, warnings


def remove_friend(db: Session, store: CoverStore, friend: Friend) -> int:
    """Delete the FRIEND and all their rows, then the cover files no one else uses; returns
    how many files were deleted. The caller commits."""
    theirs = db.execute(
        select(FriendWorkRow.cover_original, FriendWorkRow.cover_key).where(
            FriendWorkRow.friend_id == friend.id, FriendWorkRow.cover_key.is_not(None)
        )
    ).all()
    db.execute(delete(Friend).where(Friend.id == friend.id))
    db.flush()
    originals, keys = used_cover_files(db)
    deleted = 0
    for original, key in theirs:
        if original and original not in originals:
            path = store.original_path(original)
            if path.exists():
                path.unlink()
                deleted += 1
        if key and key not in keys:
            for kind in ("full", "tile", "thumb"):
                path = store.derivative_path(kind, key)
                if path.exists():
                    path.unlink()
                    deleted += 1
    return deleted
