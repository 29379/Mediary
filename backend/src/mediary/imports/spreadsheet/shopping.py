"""The SHOPPING LIST importer (stage 32): the spreadsheet's `shoping spree` sheet → SHOPS with
budgets, shopping items and PRICE OFFERS. The layout is data (`defaults/shopping.toml`).

Re-runnable: items are keyed on their normalised name, offers on (name, occurrence, SHOP), in
the rows' own `source_key` columns (`import_links` points at SESSIONS only), so a re-run
updates prices and buy marks instead of duplicating. A new item is linked to a hardware
PLATFORM of the same name, else to the one ENTRY of the layout's MEDIUM with that title (its
first want line, or a new one on "Any platform"), else it stays a named item. An existing
item keeps the target the user gave it.
"""

import tomllib
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from pathlib import Path

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from mediary.imports.matching import normalise_title
from mediary.imports.report import ImportReport
from mediary.imports.spreadsheet.reader import CellValue, SheetRow, open_workbook
from mediary.library import protection
from mediary.library.enums import Medium, PlatformKind
from mediary.library.models import Entry, Platform, Work
from mediary.library.seed import ANY_PLATFORM
from mediary.library.wanted import add_want_line
from mediary.shopping.models import PriceOffer, Shop, ShoppingItem

IMPORTER = "shopping"


class ShopColumns(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    budget_header: str
    price_header: str
    buy_header: str


class ShoppingSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    sheet: str
    item_header: str
    medium: Medium
    minor_units: int
    no_offer_prices: tuple[float, ...]
    shops: tuple[ShopColumns, ...]


@cache
def load_shopping_spec() -> ShoppingSpec:
    text = (
        resources.files("mediary.imports.spreadsheet")
        .joinpath("defaults/shopping.toml")
        .read_text("utf-8")
    )
    return ShoppingSpec.model_validate(tomllib.loads(text))


@dataclass(frozen=True)
class SheetOffer:
    shop: str
    price: int  # minor units
    buy: bool


@dataclass(frozen=True)
class SheetItem:
    row: int
    name: str
    key: str  # normalised name
    occurrence: int  # 1 for the first row with this name, 2 for the next...
    offers: tuple[SheetOffer, ...]


@dataclass
class ShoppingSheet:
    budgets: dict[str, int | None] = field(default_factory=dict)  # SHOP → minor units
    items: list[SheetItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _find(cells: Mapping[str, CellValue], header: str) -> str | None:
    wanted = header.strip().casefold()
    return next(
        (col for col, v in cells.items() if isinstance(v, str) and v.strip().casefold() == wanted),
        None,
    )


def _amount(value: CellValue, spec: ShoppingSpec) -> int | None:
    if isinstance(value, bool) or not isinstance(value, float | int):
        return None
    if value < 0:
        return None
    return round(value * spec.minor_units)


def parse_sheet(rows: Iterable[SheetRow], spec: ShoppingSpec) -> ShoppingSheet:
    """Pure: the budgets and the item rows of the sheet. A price missing, negative or one of
    `no_offer_prices` makes no offer; a row without a name is skipped."""
    found = ShoppingSheet()
    budget_columns: dict[str, str] | None = None
    item_column: str | None = None
    price_columns: dict[str, tuple[str | None, str | None]] = {}
    seen: Counter[str] = Counter()
    no_offer = {round(p * spec.minor_units) for p in spec.no_offer_prices}
    for row in rows:
        cells = row.cells
        if item_column is None:  # above the items: the budget headers, their values, the header
            header = _find(cells, spec.item_header)
            if header is not None:
                item_column = header
                price_columns = {
                    s.name: (_find(cells, s.price_header), _find(cells, s.buy_header))
                    for s in spec.shops
                }
            elif budget_columns is None:
                columns = {s.name: _find(cells, s.budget_header) for s in spec.shops}
                if any(columns.values()):
                    budget_columns = {name: col for name, col in columns.items() if col}
            elif not found.budgets:
                found.budgets = {
                    name: _amount(cells.get(col), spec) for name, col in budget_columns.items()
                }
            continue
        raw = cells.get(item_column)
        name = raw.strip() if isinstance(raw, str) else ""
        if not name:
            continue
        key = normalise_title(name) or name.casefold()
        seen[key] += 1
        offers: list[SheetOffer] = []
        for shop, (price_col, buy_col) in price_columns.items():
            price = _amount(cells.get(price_col), spec) if price_col else None
            if price is None or price in no_offer:
                continue
            buy = cells.get(buy_col) is True if buy_col else False
            offers.append(SheetOffer(shop, price, buy))
        found.items.append(SheetItem(row.number, name, key, seen[key], tuple(offers)))
    if item_column is None:
        found.warnings.append(f"no {spec.item_header!r} header row found; no items read")
    missing = [s.name for s in spec.shops if s.name not in found.budgets]
    if missing:
        found.warnings.append(f"no budget found for {', '.join(missing)}")
    return found


class _Import:
    def __init__(self, db: Session, spec: ShoppingSpec, report: ImportReport) -> None:
        self.db = db
        self.spec = spec
        self.report = report
        self.shops = {shop.name.casefold(): shop for shop in db.scalars(select(Shop))}
        self.items = {
            item.source_key: item
            for item in db.scalars(
                select(ShoppingItem)
                .where(ShoppingItem.source_key.is_not(None))
                .options(selectinload(ShoppingItem.offers))
            )
        }
        self.known_offers = {
            offer.source_key: offer
            for item in self.items.values()
            for offer in item.offers
            if offer.source_key is not None
        }
        self.taken_lines = set(
            db.scalars(
                select(ShoppingItem.want_line_id).where(ShoppingItem.want_line_id.is_not(None))
            )
        )
        self.taken_platforms = set(
            db.scalars(
                select(ShoppingItem.platform_id).where(ShoppingItem.platform_id.is_not(None))
            )
        )
        self.hardware = {
            p.name.casefold(): p
            for p in db.scalars(select(Platform).where(Platform.kind == PlatformKind.HARDWARE))
        }
        self.entries: dict[str, list[Entry]] = {}
        for entry in db.scalars(
            select(Entry)
            .join(Work)
            .where(Work.medium == spec.medium)
            .options(selectinload(Entry.work), selectinload(Entry.want_lines))
        ):
            titles = {entry.work.original_title, entry.work.polish_title}
            for key in {normalise_title(t) for t in titles if t}:
                self.entries.setdefault(key, []).append(entry)
        self.any_platform = db.scalar(select(Platform).where(Platform.name == ANY_PLATFORM))
        self.defaults = protection.load_defaults(db)

    def shop(self, name: str, budget: int | None) -> Shop:
        shop = self.shops.get(name.casefold())
        if shop is None:
            shop = Shop(name=name, budget=budget)
            self.db.add(shop)
            self.shops[name.casefold()] = shop
            self.report.count("shops created")
        elif shop.budget != budget:
            shop.budget = budget
            self.report.count("shop budgets updated")
        return shop

    def item(self, row: SheetItem) -> ShoppingItem:
        source_key = f"{IMPORTER}:{row.key}"
        item = self.items.get(source_key)
        if item is not None:
            return item
        item = ShoppingItem(name=row.name, source_key=source_key)
        hardware = self.hardware.get(row.name.casefold())
        matches = self.entries.get(row.key, [])
        if hardware is not None and hardware.id not in self.taken_platforms:
            item.platform = hardware
            self.taken_platforms.add(hardware.id)
            self.report.count("items linked to hardware")
        elif len(matches) == 1:
            self.link_entry(item, matches[0])
        else:
            if len(matches) > 1:
                self.report.warn(f"{row.name!r} matches {len(matches)} entries; left unlinked")
            self.report.count("items without a library match")
        self.db.add(item)
        self.items[source_key] = item
        self.report.count("items created")
        return item

    def link_entry(self, item: ShoppingItem, entry: Entry) -> None:
        lines = sorted(entry.want_lines, key=lambda line: line.platform.name.casefold())
        line = next((line for line in lines if line.id not in self.taken_lines), None)
        protected = protection.is_protected(entry, self.defaults)  # PROTECTED (stage 48)
        if line is None and not lines and self.any_platform is not None and protected:
            self.report.count(f"want lines {protection.SKIPPED}")
        elif line is None and not lines and self.any_platform is not None:
            line = add_want_line(self.db, entry, self.any_platform.id)
            self.report.count("want lines created")
        if line is None:
            self.report.count("items without a library match")
            return
        item.want_line = line
        self.taken_lines.add(line.id)
        self.report.count("items linked to want lines")

    def offers(self, row: SheetItem, item: ShoppingItem, shops: Mapping[str, Shop]) -> None:
        for sheet_offer in row.offers:
            key = f"{IMPORTER}:{row.key}#{row.occurrence}:{sheet_offer.shop}"
            offer = self.known_offers.get(key)
            if offer is None:
                offer = PriceOffer(
                    item=item,
                    shop=shops[sheet_offer.shop],
                    price=sheet_offer.price,
                    buy=sheet_offer.buy,
                    source_key=key,
                )
                self.db.add(offer)
                self.known_offers[key] = offer
                self.report.created += 1
            elif (offer.price, offer.buy) != (sheet_offer.price, sheet_offer.buy):
                offer.price, offer.buy = sheet_offer.price, sheet_offer.buy
                self.report.updated += 1
            else:
                self.report.skipped += 1


def import_shopping(
    db: Session, path: Path, *, dry_run: bool = False, spec: ShoppingSpec | None = None
) -> ImportReport:
    """Import the shopping sheet into `db` (flushed, not committed: the caller decides).
    `created` / `updated` / `skipped` count PRICE OFFERS; `read` counts item rows."""
    spec = spec or load_shopping_spec()
    report = ImportReport(importer=IMPORTER, dry_run=dry_run)
    with open_workbook(path) as workbook:
        if spec.sheet not in workbook.sheet_names:
            report.warn(f"sheet {spec.sheet!r} not found; nothing imported")
            return report
        sheet = parse_sheet(workbook.rows(spec.sheet), spec)
    report.warnings.extend(sheet.warnings)
    report.read = len(sheet.items)
    run = _Import(db, spec, report)
    shops = {s.name: run.shop(s.name, sheet.budgets.get(s.name)) for s in spec.shops}
    for row in sheet.items:
        item = run.item(row)
        run.offers(row, item, shops)
    db.flush()
    return report


def run_shopping_import(
    sessions: sessionmaker[Session], path: Path, *, dry_run: bool
) -> ImportReport:
    """Run the import in one transaction: committed, or rolled back for a dry run."""
    with sessions() as db:
        report = import_shopping(db, path, dry_run=dry_run)
        if dry_run:
            db.rollback()
        else:
            db.commit()
    return report
