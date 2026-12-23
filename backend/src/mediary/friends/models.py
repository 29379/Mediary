"""TOMBSTONES (stage 40, ADR-0019) and friends' data (stage 41, ADR-0002).

TOMBSTONES: a log of deleted rows, sent in every FRIENDS FILE.

SQLite `AFTER DELETE` triggers write the log, so every delete counts: the API's, an
importer's, a merge's and the database's own ON DELETE CASCADE (an ENTRY takes its SESSIONS,
COPIES, want lines and HALL OF FAME rows with it). The triggers are made by migration `0019`
and, for databases built with `create_all` (tests), by the `after_create` hook below.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import ForeignKey, MetaData, UniqueConstraint, event, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Mapped, mapped_column

from mediary.db import Base, Record
from mediary.library.enums import CopyFormat, DatePrecision, Medium, Status

# table → the TOMBSTONE kind written when one of its rows is deleted.
LOGGED_TABLES: dict[str, str] = {
    "entries": "entry",
    "sessions": "session",
    "copies": "copy",
    "want_lines": "want_line",
    "hof_all_time": "all_time",
    "hof_period_favourites": "period_favourite",
}


class Tombstone(Record):
    """One deleted row: its kind (`LOGGED_TABLES` values) and UUID."""

    __tablename__ = "tombstones"

    kind: Mapped[str] = mapped_column(index=True)
    entity_id: Mapped[uuid.UUID]
    deleted_at: Mapped[datetime]


def trigger_sql(table: str, kind: str) -> tuple[str, str]:
    """(create, drop) statements of one table's logging trigger. UUIDs are stored as 32 hex
    digits (SQLAlchemy's `Uuid` on SQLite); times as naive UTC like `Record`."""
    name = f"trg_{table}_tombstone"
    create = (
        f"CREATE TRIGGER IF NOT EXISTS {name} AFTER DELETE ON {table} BEGIN "
        "INSERT INTO tombstones (id, created_at, updated_at, kind, entity_id, deleted_at) "
        f"VALUES (lower(hex(randomblob(16))), datetime('now'), datetime('now'), '{kind}', "
        "OLD.id, datetime('now')); END"
    )
    return create, f"DROP TRIGGER IF EXISTS {name}"


def _create_triggers(target: MetaData, connection: Connection, **_: object) -> None:
    if connection.dialect.name != "sqlite" or "tombstones" not in target.tables:
        return
    for table, kind in LOGGED_TABLES.items():
        if table in target.tables:
            connection.execute(text(trigger_sql(table, kind)[0]))


event.listen(Base.metadata, "after_create", _create_triggers)


# --- Friends' data (stage 41, ADR-0002): separate tables, never mixed with mine ----------------
#
# Every row keeps the friend's own UUID as `remote_id` (unique per friend) and the file's
# `updated_at` as `remote_updated_at`; the primary key is Mediary's own. Deleting a FRIEND
# cascades to all of it. None of my library's queries reads these tables.


class Friend(Record):
    """An imported friend, one per install UUID."""

    __tablename__ = "friends"

    name: Mapped[str] = mapped_column(unique=True)
    install_id: Mapped[uuid.UUID] = mapped_column(unique=True)
    last_import_at: Mapped[datetime | None]
    last_exported_at: Mapped[datetime | None]  # the newest imported file's export time


def _friend_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("friends.id", ondelete="CASCADE"), index=True)


class FriendWorkRow(Record):
    __tablename__ = "friend_works"
    __table_args__ = (UniqueConstraint("friend_id", "remote_id"),)

    friend_id: Mapped[uuid.UUID] = _friend_fk()
    remote_id: Mapped[uuid.UUID]
    remote_updated_at: Mapped[datetime]
    medium: Mapped[Medium] = mapped_column(index=True)
    original_title: Mapped[str]
    polish_title: Mapped[str | None]
    release_date: Mapped[date | None]
    release_precision: Mapped[DatePrecision] = mapped_column(default=DatePrecision.UNKNOWN)
    length: Mapped[float | None]
    external_ids: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # My WORK it matched (external IDs, then fingerprint); refreshed on every import.
    local_work_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("works.id", ondelete="SET NULL"), index=True
    )
    # Its cover, reused from a local COVER or fetched (files in data/covers/).
    cover_original: Mapped[str | None]
    cover_key: Mapped[str | None]


class FriendEntryRow(Record):
    __tablename__ = "friend_entries"
    __table_args__ = (UniqueConstraint("friend_id", "remote_id"),)

    friend_id: Mapped[uuid.UUID] = _friend_fk()
    remote_id: Mapped[uuid.UUID]
    remote_updated_at: Mapped[datetime]
    work_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("friend_works.id", ondelete="CASCADE"), unique=True
    )
    priority: Mapped[int | None]


class FriendSessionRow(Record):
    __tablename__ = "friend_sessions"
    __table_args__ = (UniqueConstraint("friend_id", "remote_id"),)

    friend_id: Mapped[uuid.UUID] = _friend_fk()
    remote_id: Mapped[uuid.UUID]
    remote_updated_at: Mapped[datetime]
    entry_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("friend_entries.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int]
    status: Mapped[Status]
    start_date: Mapped[date | None]
    start_precision: Mapped[DatePrecision] = mapped_column(default=DatePrecision.UNKNOWN)
    finish_date: Mapped[date | None]
    finish_precision: Mapped[DatePrecision] = mapped_column(default=DatePrecision.UNKNOWN)
    period: Mapped[str | None]  # the friend's PERIOD name
    quality: Mapped[int | None]
    enjoyment: Mapped[int | None]
    unsplit: Mapped[bool] = mapped_column(default=False)


class FriendOwnedRow(Record):
    """A friend's COPY (`kind` copy) or want line (`kind` want); the PLATFORM by name only."""

    __tablename__ = "friend_owned"
    __table_args__ = (UniqueConstraint("friend_id", "remote_id"),)

    friend_id: Mapped[uuid.UUID] = _friend_fk()
    remote_id: Mapped[uuid.UUID]
    remote_updated_at: Mapped[datetime]
    entry_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("friend_entries.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str]  # "copy" | "want"
    platform: Mapped[str]
    format: Mapped[CopyFormat | None]


class FriendHofRow(Record):
    """A friend's 🏆 (`kind` all_time, on an entry) or ❤️ (`kind` period_favourite, on a
    session, with the PERIOD's name)."""

    __tablename__ = "friend_hof"
    __table_args__ = (UniqueConstraint("friend_id", "remote_id"),)

    friend_id: Mapped[uuid.UUID] = _friend_fk()
    remote_id: Mapped[uuid.UUID]
    remote_updated_at: Mapped[datetime]
    kind: Mapped[str]
    medium: Mapped[Medium]
    position: Mapped[int]
    entry_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("friend_entries.id", ondelete="CASCADE"), index=True
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("friend_sessions.id", ondelete="CASCADE"), index=True
    )
    period: Mapped[str | None]


class FriendPeriodRow(Record):
    __tablename__ = "friend_periods"
    __table_args__ = (UniqueConstraint("friend_id", "name"),)

    friend_id: Mapped[uuid.UUID] = _friend_fk()
    name: Mapped[str]
    start_date: Mapped[date | None]
    end_date: Mapped[date | None]
