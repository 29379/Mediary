"""SIDE DATASETS (README §10): rated sub-items of works, separate from the media library.

A dataset has SUBJECTS (e.g. games), each with ITEMS (e.g. bosses) in an explicit PLAY ORDER,
a DICTIONARY (category → group and source) and PARAMETERS (JSON, see `parameters.py`).
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mediary.db import Record
from mediary.library.enums import Visibility


class SideDataset(Record):
    __tablename__ = "side_datasets"

    name: Mapped[str] = mapped_column(unique=True)
    rating_min: Mapped[int]
    rating_max: Mapped[int]
    # 0 = "not rated": kept as an item but left out of the statistics.
    zero_unrated: Mapped[bool] = mapped_column(default=True)
    visibility: Mapped[Visibility] = mapped_column(default=Visibility.FRIENDS)
    # A `mediary.side_datasets.parameters.DatasetParameters` as JSON.
    parameters: Mapped[dict[str, Any]]

    subjects: Mapped[list[SideSubject]] = relationship(
        back_populates="dataset",
        order_by="SideSubject.position",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    dictionary: Mapped[list[SideDictionaryEntry]] = relationship(
        order_by="SideDictionaryEntry.position",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class SideSubject(Record):
    """A parent work (e.g. a game), optionally linked to a library ENTRY."""

    __tablename__ = "side_subjects"
    __table_args__ = (UniqueConstraint("dataset_id", "label"),)

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("side_datasets.id", ondelete="CASCADE"), index=True
    )
    label: Mapped[str]
    short_label: Mapped[str]
    position: Mapped[int]  # display order of the subjects, from 0
    entry_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("entries.id", ondelete="SET NULL"), index=True
    )

    dataset: Mapped[SideDataset] = relationship(back_populates="subjects")
    items: Mapped[list[SideItem]] = relationship(
        back_populates="subject",
        order_by="SideItem.play_order",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class SideItem(Record):
    """A rated sub-item (e.g. a boss). `play_order` is dense from 0 within its subject."""

    __tablename__ = "side_items"
    __table_args__ = (UniqueConstraint("subject_id", "name"),)

    subject_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("side_subjects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str]
    category: Mapped[str]  # a DICTIONARY category; an unknown one is allowed (shown as "?")
    rating: Mapped[int]
    play_order: Mapped[int]
    image_path: Mapped[str | None]
    note: Mapped[str | None]

    subject: Mapped[SideSubject] = relationship(back_populates="items")


class SideDictionaryEntry(Record):
    """DICTIONARY row: an item category → its group (e.g. Main / Optional) and source
    (base game / DLC). Labels are kept as imported and are editable."""

    __tablename__ = "side_dictionary"
    __table_args__ = (UniqueConstraint("dataset_id", "category"),)

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("side_datasets.id", ondelete="CASCADE"), index=True
    )
    category: Mapped[str]
    group: Mapped[str]
    source: Mapped[str]
    position: Mapped[int]
