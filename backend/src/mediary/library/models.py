"""Library tables: WORK, ENTRY, SESSION, PERIOD, COPY, PLATFORM, TAG, CUSTOM FIELD (README §5)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import CheckConstraint, Column, ForeignKey, Table, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mediary.db import Base, Record
from mediary.library.enums import (
    CopyFormat,
    CustomFieldType,
    DatePrecision,
    HardwareState,
    Medium,
    PeriodKind,
    PlatformKind,
    Status,
)

entry_tags = Table(
    "entry_tags",
    Base.metadata,
    Column("entry_id", ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Work(Record):
    """The thing itself, independent of the user."""

    __tablename__ = "works"

    medium: Mapped[Medium] = mapped_column(index=True)
    original_title: Mapped[str]
    polish_title: Mapped[str | None]
    release_date: Mapped[date | None]
    release_precision: Mapped[DatePrecision] = mapped_column(default=DatePrecision.UNKNOWN)
    # LENGTH in the medium's unit (defaults/media.toml); None = unknown.
    length: Mapped[float | None]
    # Medium-specific metadata (developer, director, artist, ...).
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)

    external_ids: Mapped[list[WorkExternalId]] = relationship(
        back_populates="work", cascade="all, delete-orphan"
    )
    entry: Mapped[Entry | None] = relationship(back_populates="work")


class WorkExternalId(Record):
    """One ID of a WORK at an external source. Two WORKS sharing any of them are the same."""

    __tablename__ = "work_external_ids"
    __table_args__ = (UniqueConstraint("source", "value"),)

    work_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("works.id", ondelete="CASCADE"), index=True
    )
    source: Mapped[str]
    value: Mapped[str]

    work: Mapped[Work] = relationship(back_populates="external_ids")


class Entry(Record):
    """The user's relationship with one WORK (exactly one per WORK)."""

    __tablename__ = "entries"
    __table_args__ = (CheckConstraint("priority BETWEEN 1 AND 10", name="priority_range"),)

    work_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("works.id", ondelete="CASCADE"), unique=True
    )
    # PRIORITY: 1 = most wanted.
    priority: Mapped[int | None]
    # PIN: pinned items lead their group in ascending pin_position; None = not pinned.
    pin_position: Mapped[int | None]
    # CUSTOM FIELD values keyed by CustomFieldDefinition.key.
    custom_fields: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # VISIBILITY (stage 40, ADR-0013): left out of the FRIENDS FILE, sent as a TOMBSTONE.
    hidden_from_friends: Mapped[bool] = mapped_column(default=False, server_default=text("0"))
    # PROTECTED (stage 48, ADR-0023): True / False = the owner's switch, None = the MEDIUM's
    # default (`mediary.library.protection`). No automatic process changes a protected ENTRY.
    protected: Mapped[bool | None] = mapped_column(default=None)

    work: Mapped[Work] = relationship(back_populates="entry")
    sessions: Mapped[list[EntrySession]] = relationship(
        back_populates="entry", cascade="all, delete-orphan", order_by="EntrySession.sequence"
    )
    copies: Mapped[list[Copy]] = relationship(back_populates="entry", cascade="all, delete-orphan")
    # WANT lines (stage 31): no lines = not wanted.
    want_lines: Mapped[list[WantLine]] = relationship(
        back_populates="entry", cascade="all, delete-orphan"
    )
    tags: Mapped[list[Tag]] = relationship(secondary=entry_tags)


class EntrySession(Record):
    """A SESSION: one playthrough / watch / read / listen. The highest sequence is the latest."""

    __tablename__ = "sessions"
    __table_args__ = (
        UniqueConstraint("entry_id", "sequence"),
        CheckConstraint("quality BETWEEN 1 AND 10", name="quality_range"),
        CheckConstraint("enjoyment BETWEEN 1 AND 10", name="enjoyment_range"),
    )

    entry_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"))
    sequence: Mapped[int]
    status: Mapped[Status] = mapped_column(default=Status.BACKLOG)
    start_date: Mapped[date | None]
    start_precision: Mapped[DatePrecision] = mapped_column(default=DatePrecision.UNKNOWN)
    finish_date: Mapped[date | None]
    finish_precision: Mapped[DatePrecision] = mapped_column(default=DatePrecision.UNKNOWN)
    period_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("periods.id", ondelete="SET NULL"), index=True
    )
    # QUALITY / ENJOYMENT RATING as half stars: 1-10 means 0.5-5 stars.
    quality: Mapped[int | None]
    enjoyment: Mapped[int | None]
    # UNSPLIT: both ratings were copied from one IMPORTED SCORE.
    unsplit: Mapped[bool] = mapped_column(default=False)
    # PROGRESS in the medium's length unit.
    progress: Mapped[float | None]
    # THOUGHTS NOTE (Private by default).
    note: Mapped[str | None] = mapped_column(Text)
    # The PLATFORM played / watched / read on. Says nothing about ownership (that is COPY).
    platform_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("platforms.id", ondelete="SET NULL"), index=True
    )

    entry: Mapped[Entry] = relationship(back_populates="sessions")
    period: Mapped[Period | None] = relationship()
    platform: Mapped[Platform | None] = relationship()
    imported_scores: Mapped[list[ImportedScore]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )


class ImportedScore(Record):
    """A raw rating from an import, always kept as it was."""

    __tablename__ = "imported_scores"

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    source: Mapped[str]
    value: Mapped[float]
    scale_min: Mapped[float]
    scale_max: Mapped[float]
    rated_on: Mapped[date | None]

    session: Mapped[EntrySession] = relationship(back_populates="imported_scores")


class Period(Record):
    """A named span. Undated periods (e.g. Childhood) are only assigned by hand or by import."""

    __tablename__ = "periods"
    __table_args__ = (CheckConstraint("start_date <= end_date", name="date_order"),)

    name: Mapped[str] = mapped_column(unique=True)
    kind: Mapped[PeriodKind] = mapped_column(default=PeriodKind.CUSTOM)
    start_date: Mapped[date | None]
    end_date: Mapped[date | None]


class Platform(Record):
    """A platform or format (PC, Switch 2, vinyl, ...). `media` lists the MEDIUMS it is for
    (empty = any); `format` is the COPY format it implies (3DS and Blu-ray: physical, Steam:
    digital). Every platform, format and store implies one (23/12/2026); only hardware and the
    "Either" PLATFORM (kind any) have none. Round 4, S26 note 4.

    Stage 31: `kind` (platform / format / hardware / store), `drm_free` (stores: GOG yes) and
    `hardware_state` (owned / wanted; hardware only). Hardware is never a COPY's, SESSION's or
    want line's PLATFORM."""

    __tablename__ = "platforms"

    name: Mapped[str] = mapped_column(unique=True)
    media: Mapped[list[str]] = mapped_column(default=list, server_default=text("'[]'"))
    format: Mapped[CopyFormat | None] = mapped_column(default=None)
    kind: Mapped[PlatformKind] = mapped_column(
        default=PlatformKind.PLATFORM, server_default=text("'platform'")
    )
    drm_free: Mapped[bool] = mapped_column(default=False, server_default=text("0"))
    hardware_state: Mapped[HardwareState | None] = mapped_column(default=None)

    def fits(self, medium: Medium) -> bool:
        return not self.media or medium.value in self.media


class Copy(Record):
    """An owned COPY of an ENTRY."""

    __tablename__ = "copies"

    entry_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entries.id", ondelete="CASCADE"), index=True
    )
    platform_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("platforms.id"))
    format: Mapped[CopyFormat]

    entry: Mapped[Entry] = relationship(back_populates="copies")
    platform: Mapped[Platform] = relationship()


class WantLine(Record):
    """A WANT line (stage 31, ADR-0004): the ENTRY is wanted on a PLATFORM, whose implied
    format the line copies. A line on the "Either" PLATFORM (kind any) has no format; no lines
    = not wanted. One line per ENTRY + PLATFORM (23/12/2026)."""

    __tablename__ = "want_lines"
    __table_args__ = (UniqueConstraint("entry_id", "platform_id"),)

    entry_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entries.id", ondelete="CASCADE"), index=True
    )
    platform_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("platforms.id"), index=True)
    format: Mapped[CopyFormat | None]  # always the PLATFORM's; None on "Either"

    entry: Mapped[Entry] = relationship(back_populates="want_lines")
    platform: Mapped[Platform] = relationship()


class Tag(Record):
    __tablename__ = "tags"

    name: Mapped[str] = mapped_column(unique=True)


class CustomFieldDefinition(Record):
    """A user-defined, typed field per MEDIUM. Values live in Entry.custom_fields."""

    __tablename__ = "custom_field_definitions"
    __table_args__ = (UniqueConstraint("medium", "key"),)

    medium: Mapped[Medium]
    key: Mapped[str]
    label: Mapped[str]
    field_type: Mapped[CustomFieldType]
    # Allowed values for `choice` fields.
    choices: Mapped[list[str]] = mapped_column(default=list)
    position: Mapped[int] = mapped_column(default=0)
