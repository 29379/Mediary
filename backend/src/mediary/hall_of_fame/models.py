"""HALL OF FAME tables. Caps come from defaults/media.toml; a list over its cap is OVER CAP."""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mediary.db import Record
from mediary.library.enums import Medium
from mediary.library.models import Entry, EntrySession, Period


class AllTimeItem(Record):
    """An ENTRY on its MEDIUM's ALL-TIME LIST (🏆)."""

    __tablename__ = "hof_all_time"

    medium: Mapped[Medium] = mapped_column(index=True)
    entry_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entries.id", ondelete="CASCADE"), unique=True
    )
    position: Mapped[int]

    entry: Mapped[Entry] = relationship()


class PeriodFavourite(Record):
    """A SESSION among a PERIOD's favourites (❤️) for one MEDIUM."""

    __tablename__ = "hof_period_favourites"
    __table_args__ = (UniqueConstraint("period_id", "session_id"),)

    period_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("periods.id", ondelete="CASCADE"))
    medium: Mapped[Medium]
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"))
    position: Mapped[int]

    period: Mapped[Period] = relationship()
    session: Mapped[EntrySession] = relationship()
