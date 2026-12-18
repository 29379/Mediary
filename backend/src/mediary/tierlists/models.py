"""TIER LISTS and RANKINGS (README §6): cover tiles placed in tiers, or in one ordered list.

A TIER LIST has ordered tiers (label, colour) and placements (an ENTRY in a tier, at a position).
A RANKING has no tiers: its placements have no tier and their position is the rank.
ENTRIES not placed are the candidate tray (suggested by the list's scope filter).
"""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import Any

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mediary.db import Record
from mediary.library.enums import Medium


class TierListKind(StrEnum):
    TIER_LIST = "tier_list"
    RANKING = "ranking"


class TierList(Record):
    __tablename__ = "tier_lists"

    name: Mapped[str]
    medium: Mapped[Medium]
    kind: Mapped[TierListKind] = mapped_column(default=TierListKind.TIER_LIST)
    # A `mediary.tierlists.scope.TierScope` as JSON: which ENTRIES are suggested as candidates.
    scope: Mapped[dict[str, Any]] = mapped_column(default=dict)

    tiers: Mapped[list[Tier]] = relationship(
        order_by="Tier.position", cascade="all, delete-orphan", passive_deletes=True
    )
    placements: Mapped[list[Placement]] = relationship(
        order_by="Placement.position", cascade="all, delete-orphan", passive_deletes=True
    )


class Tier(Record):
    __tablename__ = "tier_list_tiers"

    tier_list_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tier_lists.id", ondelete="CASCADE"), index=True
    )
    label: Mapped[str]
    colour: Mapped[str]  # "#rrggbb"
    position: Mapped[int]  # from 0, top tier first


class Placement(Record):
    """An ENTRY on a list: in a tier (TIER LIST) or none (RANKING), at a position within it."""

    __tablename__ = "tier_list_placements"
    __table_args__ = (UniqueConstraint("tier_list_id", "entry_id"),)

    tier_list_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tier_lists.id", ondelete="CASCADE"), index=True
    )
    entry_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entries.id", ondelete="CASCADE"), index=True
    )
    tier_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tier_list_tiers.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]
