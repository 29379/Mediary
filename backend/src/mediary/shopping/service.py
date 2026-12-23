"""SHOPPING LIST editing and listing (stage 32). Functions flush; the caller commits.

The item-target rule (design tree A3): an item points at a want line or at a hardware PLATFORM,
never both, and at most one item points at each. An item with neither is a named item.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from mediary.library.enums import Medium, PlatformKind
from mediary.library.models import Entry, Platform, WantLine
from mediary.preferences.service import display_title, load_preferences
from mediary.shopping.budget import BudgetState, OfferAmount, budget_state
from mediary.shopping.models import PriceOffer, Shop, ShoppingItem


class ShoppingNotFoundError(LookupError):
    pass


class ShoppingConflictError(ValueError):
    """A SHOP name is taken, or the want line / PLATFORM already has an item (409)."""


class ShoppingRuleError(ValueError):
    """The item-target rule or another value rule is broken (422)."""


def _get[T](db: Session, model: type[T], record_id: uuid.UUID, what: str) -> T:
    found = db.get(model, record_id)
    if found is None:
        raise ShoppingNotFoundError(f"{what} not found")
    return found


def get_shop(db: Session, shop_id: uuid.UUID) -> Shop:
    return _get(db, Shop, shop_id, "shop")


def get_item(db: Session, item_id: uuid.UUID) -> ShoppingItem:
    return _get(db, ShoppingItem, item_id, "shopping item")


def get_offer(db: Session, offer_id: uuid.UUID) -> PriceOffer:
    return _get(db, PriceOffer, offer_id, "price offer")


def _amount(value: Any, what: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ShoppingRuleError(f"{what} must be a whole, non-negative amount")
    return value


# --- SHOPS -----------------------------------------------------------------------------------


def _shop_name(db: Session, name: str, own: uuid.UUID | None) -> str:
    name = name.strip()
    if not name:
        raise ShoppingRuleError("a shop needs a name")
    taken = db.scalar(select(Shop.id).where(func.lower(Shop.name) == name.lower()))
    if taken is not None and taken != own:
        raise ShoppingConflictError(f"a shop named {name} already exists")
    return name


def create_shop(db: Session, name: str, budget: int | None) -> Shop:
    shop = Shop(
        name=_shop_name(db, name, None),
        budget=None if budget is None else _amount(budget, "a budget"),
    )
    db.add(shop)
    db.flush()
    return shop


def update_shop(db: Session, shop: Shop, changes: Mapping[str, Any]) -> Shop:
    """`name` and / or `budget` (None clears the budget), only the keys given."""
    if "name" in changes:
        shop.name = _shop_name(db, str(changes["name"]), shop.id)
    if "budget" in changes:
        budget = changes["budget"]
        shop.budget = None if budget is None else _amount(budget, "a budget")
    db.flush()
    return shop


def delete_shop(db: Session, shop: Shop) -> None:
    """Deletes the SHOP and its offers (the items stay)."""
    db.delete(shop)
    db.flush()


# --- Items -----------------------------------------------------------------------------------


def _target_check(
    db: Session,
    item_id: uuid.UUID | None,
    want_line_id: uuid.UUID | None,
    platform_id: uuid.UUID | None,
) -> tuple[WantLine | None, Platform | None]:
    """The A3 rule: a want line or a hardware PLATFORM, never both, each used by one item."""
    if want_line_id is not None and platform_id is not None:
        raise ShoppingRuleError("an item points at a want line or at hardware, not both")
    line = None if want_line_id is None else db.get(WantLine, want_line_id)
    if want_line_id is not None and line is None:
        raise ShoppingRuleError("that want line doesn't exist")
    platform = None if platform_id is None else db.get(Platform, platform_id)
    if platform_id is not None and (platform is None or platform.kind is not PlatformKind.HARDWARE):
        raise ShoppingRuleError("only a hardware platform can be a shopping item")
    column, value = (
        (ShoppingItem.want_line_id, want_line_id)
        if want_line_id is not None
        else (ShoppingItem.platform_id, platform_id)
    )
    if value is not None:
        taken = db.scalar(select(ShoppingItem.id).where(column == value))
        if taken is not None and taken != item_id:
            raise ShoppingConflictError("that is already on the shopping list")
    return line, platform


def _default_name(line: WantLine | None, platform: Platform | None) -> str | None:
    if line is not None:
        return line.entry.work.original_title
    return None if platform is None else platform.name


def create_item(
    db: Session,
    *,
    name: str | None = None,
    want_line_id: uuid.UUID | None = None,
    platform_id: uuid.UUID | None = None,
    source_key: str | None = None,
) -> ShoppingItem:
    line, platform = _target_check(db, None, want_line_id, platform_id)
    label = (name or "").strip() or _default_name(line, platform)
    if not label:
        raise ShoppingRuleError("an item needs a name, a want line or a hardware platform")
    item = ShoppingItem(name=label, want_line=line, platform=platform, source_key=source_key)
    db.add(item)
    db.flush()
    return item


def update_item(db: Session, item: ShoppingItem, changes: Mapping[str, Any]) -> ShoppingItem:
    """`name`, `want_line_id`, `platform_id` (None unlinks), only the keys given; the result
    must still follow the A3 rule."""
    want_line_id = changes.get("want_line_id", item.want_line_id)
    platform_id = changes.get("platform_id", item.platform_id)
    line, platform = _target_check(db, item.id, want_line_id, platform_id)
    if "name" in changes:
        name = str(changes["name"] or "").strip()
        if not name:
            raise ShoppingRuleError("an item needs a name")
        item.name = name
    item.want_line, item.platform = line, platform
    db.flush()
    return item


def delete_item(db: Session, item: ShoppingItem) -> None:
    db.delete(item)
    db.flush()


# --- Offers ----------------------------------------------------------------------------------


def add_offer(
    db: Session,
    item: ShoppingItem,
    shop_id: uuid.UUID,
    price: int,
    *,
    buy: bool = False,
    source_key: str | None = None,
) -> PriceOffer:
    shop = db.get(Shop, shop_id)
    if shop is None:
        raise ShoppingRuleError("that shop doesn't exist")
    offer = PriceOffer(
        item=item, shop=shop, price=_amount(price, "a price"), buy=buy, source_key=source_key
    )
    db.add(offer)
    db.flush()
    return offer


def update_offer(db: Session, offer: PriceOffer, changes: Mapping[str, Any]) -> PriceOffer:
    """`shop_id`, `price` and / or `buy`, only the keys given."""
    if changes.get("shop_id") is not None:
        shop = db.get(Shop, changes["shop_id"])
        if shop is None:
            raise ShoppingRuleError("that shop doesn't exist")
        offer.shop = shop
    if changes.get("price") is not None:
        offer.price = _amount(changes["price"], "a price")
    if changes.get("buy") is not None:
        offer.buy = bool(changes["buy"])
    db.flush()
    return offer


def delete_offer(db: Session, offer: PriceOffer) -> None:
    db.delete(offer)
    db.flush()


# --- Listing ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class ShopView:
    shop: Shop
    state: BudgetState


@dataclass(frozen=True)
class ItemView:
    item: ShoppingItem
    label: str  # the ENTRY's title (title preference) or the hardware's name, else the name
    entry_id: uuid.UUID | None
    medium: Medium | None
    platform_name: str | None  # the want line's PLATFORM, or the hardware item
    offers: list[PriceOffer]


@dataclass(frozen=True)
class ShoppingList:
    shops: list[ShopView]
    items: list[ItemView]


def _item_view(item: ShoppingItem, title_of: Any) -> ItemView:
    line = item.want_line
    if line is not None:
        entry: Entry = line.entry
        work = entry.work
        return ItemView(
            item, title_of(work), entry.id, work.medium, line.platform.name, _sorted(item)
        )
    if item.platform is not None:
        return ItemView(item, item.platform.name, None, None, item.platform.name, _sorted(item))
    return ItemView(item, item.name, None, None, None, _sorted(item))


def _sorted(item: ShoppingItem) -> list[PriceOffer]:
    return sorted(item.offers, key=lambda offer: (offer.shop.name.casefold(), offer.price))


def list_shopping(db: Session) -> ShoppingList:
    """The SHOPS (by name, with their budget state) and the items (by label, with their offers)
    in a fixed number of queries."""
    preferences = load_preferences(db)
    shops = list(db.scalars(select(Shop).order_by(func.lower(Shop.name))))
    items = list(
        db.scalars(
            select(ShoppingItem).options(
                selectinload(ShoppingItem.offers).selectinload(PriceOffer.shop),
                selectinload(ShoppingItem.platform),
                selectinload(ShoppingItem.want_line).options(
                    selectinload(WantLine.platform),
                    selectinload(WantLine.entry).selectinload(Entry.work),
                ),
            )
        )
    )
    offers_by_shop: dict[uuid.UUID, list[OfferAmount]] = {shop.id: [] for shop in shops}
    for item in items:
        for offer in item.offers:
            offers_by_shop[offer.shop_id].append(OfferAmount(offer.price, offer.buy))

    def title_of(work: Any) -> str:
        return display_title(work.original_title, work.polish_title, preferences)

    views = sorted(
        (_item_view(item, title_of) for item in items),
        key=lambda view: (view.label.casefold(), view.platform_name or ""),
    )
    return ShoppingList(
        shops=[
            ShopView(shop, budget_state(shop.budget, offers_by_shop[shop.id])) for shop in shops
        ],
        items=views,
    )
