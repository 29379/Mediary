"""SHOPPING LIST tables (stage 32, README §5; design tree A3).

Money is one unnamed currency, stored as integer minor units (grosze / cents): 800 PLN is
80000. A shopping item points at a want line or at a hardware PLATFORM, never both (A3); an
item with neither is a named item (e.g. an imported row nothing in the library matches).
"""

from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mediary.db import Record
from mediary.library.models import Platform, WantLine


class Shop(Record):
    """A SHOP with an optional budget (minor units; None = no budget)."""

    __tablename__ = "shops"

    name: Mapped[str] = mapped_column(unique=True)
    budget: Mapped[int | None]


class ShoppingItem(Record):
    """A wanted thing to buy, at most one per want line and per hardware PLATFORM. Deleting
    its want line keeps the item (by name) and its offers; a hardware PLATFORM an item uses
    can't be deleted (the PLATFORM delete rule, ADR-0011)."""

    __tablename__ = "shopping_items"
    __table_args__ = (
        CheckConstraint("want_line_id IS NULL OR platform_id IS NULL", name="one_target"),
    )

    name: Mapped[str]
    want_line_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("want_lines.id", ondelete="SET NULL"), unique=True
    )
    platform_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("platforms.id"), unique=True)
    # The importer's key for this item (re-runs update instead of duplicating); None = by hand.
    source_key: Mapped[str | None] = mapped_column(unique=True)

    want_line: Mapped[WantLine | None] = relationship()
    platform: Mapped[Platform | None] = relationship()
    offers: Mapped[list[PriceOffer]] = relationship(
        back_populates="item", cascade="all, delete-orphan", passive_deletes=True
    )


class PriceOffer(Record):
    """One SHOP's price for an item; several per SHOP are fine (the same game at three prices).
    `buy` marks the offers the SHOP's budget pays for."""

    __tablename__ = "price_offers"
    __table_args__ = (CheckConstraint("price >= 0", name="price_not_negative"),)

    item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("shopping_items.id", ondelete="CASCADE"), index=True
    )
    shop_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("shops.id", ondelete="CASCADE"), index=True
    )
    price: Mapped[int]  # minor units
    buy: Mapped[bool] = mapped_column(default=False, server_default=text("0"))
    source_key: Mapped[str | None] = mapped_column(unique=True)  # the importer's key

    item: Mapped[ShoppingItem] = relationship(back_populates="offers")
    shop: Mapped[Shop] = relationship()
