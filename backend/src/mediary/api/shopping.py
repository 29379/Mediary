"""SHOPPING LIST routes (stage 32; thin, logic in mediary.shopping.service). Amounts are integer
minor units (grosze / cents) of one unnamed currency. Every write returns the whole list."""

import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, NonNegativeInt

from mediary.api.deps import Db
from mediary.library.enums import Medium
from mediary.shopping import service
from mediary.shopping.service import ShoppingList

router = APIRouter(prefix="/api/shopping", tags=["shopping"])


class ShopOut(BaseModel):
    id: uuid.UUID
    name: str
    budget: int | None  # minor units; None = no budget
    spent: int  # the offers marked buy
    remaining: int | None  # budget - spent; negative = over budget


class PriceOfferOut(BaseModel):
    id: uuid.UUID
    shop_id: uuid.UUID
    price: int
    buy: bool


class ShoppingItemOut(BaseModel):
    id: uuid.UUID
    name: str
    label: str  # the ENTRY's title (title preference), the hardware's name, else `name`
    want_line_id: uuid.UUID | None
    platform_id: uuid.UUID | None  # a hardware PLATFORM item
    entry_id: uuid.UUID | None  # the want line's ENTRY
    medium: Medium | None
    platform_name: str | None  # the want line's PLATFORM, or the hardware
    offers: list[PriceOfferOut]


class ShoppingOut(BaseModel):
    shops: list[ShopOut]
    items: list[ShoppingItemOut]


class ShopIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    budget: NonNegativeInt | None = None


class ShopPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    budget: NonNegativeInt | None = None  # send null to clear it


class ItemIn(BaseModel):
    """A want line, a hardware PLATFORM or neither (then `name` is required); never both."""

    name: str | None = Field(default=None, max_length=200)
    want_line_id: uuid.UUID | None = None
    platform_id: uuid.UUID | None = None


class ItemPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    want_line_id: uuid.UUID | None = None  # send null to unlink
    platform_id: uuid.UUID | None = None


class OfferIn(BaseModel):
    shop_id: uuid.UUID
    price: NonNegativeInt
    buy: bool = False


class OfferPatch(BaseModel):
    shop_id: uuid.UUID | None = None
    price: NonNegativeInt | None = None
    buy: bool | None = None


def _out(found: ShoppingList) -> ShoppingOut:
    return ShoppingOut(
        shops=[
            ShopOut(
                id=view.shop.id,
                name=view.shop.name,
                budget=view.state.budget,
                spent=view.state.spent,
                remaining=view.state.remaining,
            )
            for view in found.shops
        ],
        items=[
            ShoppingItemOut(
                id=view.item.id,
                name=view.item.name,
                label=view.label,
                want_line_id=view.item.want_line_id,
                platform_id=view.item.platform_id,
                entry_id=view.entry_id,
                medium=view.medium,
                platform_name=view.platform_name,
                offers=[
                    PriceOfferOut(id=o.id, shop_id=o.shop_id, price=o.price, buy=o.buy)
                    for o in view.offers
                ],
            )
            for view in found.items
        ],
    )


def _list(db: Db) -> ShoppingOut:
    db.expire_all()
    return _out(service.list_shopping(db))


_RESPONSES: dict[int | str, dict[str, str]] = {
    409: {"description": "the name is taken, or it is already on the list"},
    422: {"description": "the item-target rule or a value rule is broken"},
}


def _http(error: Exception) -> HTTPException:
    if isinstance(error, service.ShoppingNotFoundError):
        return HTTPException(404, str(error))
    if isinstance(error, service.ShoppingConflictError):
        return HTTPException(409, str(error))
    return HTTPException(422, str(error))


_ERRORS = (
    service.ShoppingNotFoundError,
    service.ShoppingConflictError,
    service.ShoppingRuleError,
)


@router.get("")
def get_shopping(db: Db) -> ShoppingOut:
    """The SHOPS with budget, spent and remaining, and the items with their PRICE OFFERS."""
    return _list(db)


@router.post("/shops", status_code=201, responses=_RESPONSES)
def create_shop(body: ShopIn, db: Db) -> ShoppingOut:
    try:
        service.create_shop(db, body.name, body.budget)
    except _ERRORS as error:
        raise _http(error) from error
    return _list(db)


@router.patch("/shops/{shop_id}", responses=_RESPONSES)
def update_shop(shop_id: uuid.UUID, body: ShopPatch, db: Db) -> ShoppingOut:
    changes = body.model_dump(exclude_unset=True)
    if changes.get("name", "") is None:
        del changes["name"]
    try:
        service.update_shop(db, service.get_shop(db, shop_id), changes)
    except _ERRORS as error:
        raise _http(error) from error
    return _list(db)


@router.delete("/shops/{shop_id}")
def delete_shop(shop_id: uuid.UUID, db: Db) -> ShoppingOut:
    """Delete a SHOP and its offers; the items stay."""
    try:
        service.delete_shop(db, service.get_shop(db, shop_id))
    except _ERRORS as error:
        raise _http(error) from error
    return _list(db)


@router.post("/items", status_code=201, responses=_RESPONSES)
def create_item(body: ItemIn, db: Db) -> ShoppingOut:
    """Add an item: a want line, a hardware PLATFORM, or a name only; never both targets
    (422), and one item per want line / PLATFORM (409)."""
    try:
        service.create_item(
            db, name=body.name, want_line_id=body.want_line_id, platform_id=body.platform_id
        )
    except _ERRORS as error:
        raise _http(error) from error
    return _list(db)


@router.patch("/items/{item_id}", responses=_RESPONSES)
def update_item(item_id: uuid.UUID, body: ItemPatch, db: Db) -> ShoppingOut:
    changes = body.model_dump(exclude_unset=True)
    if changes.get("name", "") is None:
        del changes["name"]
    try:
        service.update_item(db, service.get_item(db, item_id), changes)
    except _ERRORS as error:
        raise _http(error) from error
    return _list(db)


@router.delete("/items/{item_id}")
def delete_item(item_id: uuid.UUID, db: Db) -> ShoppingOut:
    try:
        service.delete_item(db, service.get_item(db, item_id))
    except _ERRORS as error:
        raise _http(error) from error
    return _list(db)


@router.post("/items/{item_id}/offers", status_code=201, responses=_RESPONSES)
def add_offer(item_id: uuid.UUID, body: OfferIn, db: Db) -> ShoppingOut:
    try:
        item = service.get_item(db, item_id)
        service.add_offer(db, item, body.shop_id, body.price, buy=body.buy)
    except _ERRORS as error:
        raise _http(error) from error
    return _list(db)


@router.patch("/offers/{offer_id}", responses=_RESPONSES)
def update_offer(offer_id: uuid.UUID, body: OfferPatch, db: Db) -> ShoppingOut:
    try:
        offer = service.get_offer(db, offer_id)
        service.update_offer(db, offer, body.model_dump(exclude_unset=True))
    except _ERRORS as error:
        raise _http(error) from error
    return _list(db)


@router.delete("/offers/{offer_id}")
def delete_offer(offer_id: uuid.UUID, db: Db) -> ShoppingOut:
    try:
        service.delete_offer(db, service.get_offer(db, offer_id))
    except _ERRORS as error:
        raise _http(error) from error
    return _list(db)
