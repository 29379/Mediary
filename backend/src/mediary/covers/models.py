"""COVER records: one row per image an ENTRY has had, with its history (README §8)."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import JSON, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mediary.covers.autocrop import Box
from mediary.covers.enums import CropMethod
from mediary.db import Record, utcnow
from mediary.library.models import Entry


class Cover(Record):
    """One image of one ENTRY: where it came from, how it was cropped, and its state.

    At most one cover per entry is `current`. A `rejected` cover, its URL and its original hash
    are skipped by later re-fetches; every hash an entry ever had stays here as history.
    """

    __tablename__ = "covers"
    __table_args__ = (UniqueConstraint("entry_id", "original_hash"),)

    entry_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"))
    # Source site: steam, rawg, wikidata, spreadsheet, upload, ...
    source: Mapped[str]
    url: Mapped[str | None]
    fetched_at: Mapped[datetime] = mapped_column(default=utcnow)
    # The original file under data/covers/orig/ and its size (after EXIF orientation).
    original_hash: Mapped[str] = mapped_column(index=True)
    original_file: Mapped[str]
    width: Mapped[int]
    height: Mapped[int]
    # [left, top, right, bottom] in original pixels; None = the whole image.
    crop_box: Mapped[list[int] | None] = mapped_column(JSON)
    method: Mapped[CropMethod]
    # Auto-crop confidence 0-1 (None for manual crops).
    score: Mapped[float | None]
    # Shared file key of the full / tile / thumb WebP derivatives; None = not rendered yet.
    derivative_key: Mapped[str | None]
    rejected: Mapped[bool] = mapped_column(default=False)
    current: Mapped[bool] = mapped_column(default=False)
    # COVERS TO CHECK: the auto-crop was unsure; cleared when the user accepts or re-crops.
    to_check: Mapped[bool] = mapped_column(default=False, index=True)

    entry: Mapped[Entry] = relationship()

    @property
    def box(self) -> Box:
        """The crop box as a tuple (the whole image when none is stored)."""
        if self.crop_box is None:
            return 0, 0, self.width, self.height
        left, top, right, bottom = self.crop_box
        return left, top, right, bottom


def set_current(covers: Iterable[Cover], chosen: Cover) -> None:
    """Make `chosen` the entry's only current cover (pass all of that entry's covers)."""
    for cover in covers:
        cover.current = cover is chosen
    chosen.current = True
    chosen.rejected = False
