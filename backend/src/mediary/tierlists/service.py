"""Database operations on TIER LISTS and RANKINGS. Callers commit; functions only flush."""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from mediary.covers.models import Cover
from mediary.library.enums import DatePrecision, Medium
from mediary.library.models import Entry, Work
from mediary.library.rules import latest_session
from mediary.preferences.service import display_title, load_preferences
from mediary.tierlists import placement
from mediary.tierlists.models import Placement, Tier, TierList, TierListKind
from mediary.tierlists.scope import CandidateFacts, TierScope, in_scope
from mediary.tierlists.settings import TierDefault, load_tierlist_settings


class InvalidValueError(ValueError):
    """A request the list can't take (a tier on a RANKING, an entry of another MEDIUM, …)."""


@dataclass(frozen=True)
class TierSpec:
    label: str
    colour: str


@dataclass(frozen=True)
class Tile:
    """What a tile shows: the title (in the preferred language), year and current cover."""

    entry_id: uuid.UUID
    title: str
    year: int | None
    cover_key: str | None  # the current cover's derivative key; None = a TITLE TILE


# --- lists ---------------------------------------------------------------------------------


def list_tier_lists(db: Session, medium: Medium | None = None) -> list[TierList]:
    query = select(TierList).options(selectinload(TierList.placements)).order_by(TierList.name)
    if medium is not None:
        query = query.where(TierList.medium == medium)
    return list(db.scalars(query))


def get_tier_list(db: Session, list_id: uuid.UUID) -> TierList | None:
    return db.get(TierList, list_id)


def scope_of(tier_list: TierList) -> TierScope:
    return TierScope.model_validate(tier_list.scope)


def create_tier_list(
    db: Session,
    *,
    name: str,
    medium: Medium,
    kind: TierListKind,
    scope: TierScope,
    tiers: Sequence[TierSpec] | None = None,
) -> TierList:
    """A new list; a TIER LIST without `tiers` gets the default tiers, a RANKING none."""
    if kind is TierListKind.RANKING and tiers:
        raise InvalidValueError("a ranking has no tiers")
    if kind is TierListKind.TIER_LIST and tiers is None:
        tiers = [TierSpec(t.label, t.colour) for t in _default_tiers()]
    tier_list = TierList(name=name, medium=medium, kind=kind, scope=scope.model_dump(mode="json"))
    tier_list.tiers = [
        Tier(label=spec.label, colour=spec.colour, position=index)
        for index, spec in enumerate(tiers or [])
    ]
    db.add(tier_list)
    db.flush()
    return tier_list


def update_tier_list(
    db: Session, tier_list: TierList, *, name: str | None = None, scope: TierScope | None = None
) -> None:
    if name is not None:
        tier_list.name = name
    if scope is not None:
        tier_list.scope = scope.model_dump(mode="json")
    db.flush()


def delete_tier_list(db: Session, tier_list: TierList) -> None:
    db.delete(tier_list)
    db.flush()


def _default_tiers() -> tuple[TierDefault, ...]:
    return load_tierlist_settings().default_tiers


# --- tiers ---------------------------------------------------------------------------------


def get_tier(tier_list: TierList, tier_id: uuid.UUID) -> Tier | None:
    return next((tier for tier in tier_list.tiers if tier.id == tier_id), None)


def add_tier(db: Session, tier_list: TierList, spec: TierSpec) -> Tier:
    """A new tier at the bottom."""
    if tier_list.kind is TierListKind.RANKING:
        raise InvalidValueError("a ranking has no tiers")
    tier = Tier(label=spec.label, colour=spec.colour, position=len(tier_list.tiers))
    tier_list.tiers.append(tier)
    db.flush()
    return tier


def update_tier(
    db: Session, tier: Tier, *, label: str | None = None, colour: str | None = None
) -> None:
    if label is not None:
        tier.label = label
    if colour is not None:
        tier.colour = colour
    db.flush()


def delete_tier(db: Session, tier_list: TierList, tier: Tier) -> None:
    """Remove a tier; its tiles go back to the candidate tray."""
    for item in [p for p in tier_list.placements if p.tier_id == tier.id]:
        tier_list.placements.remove(item)
    tier_list.tiers.remove(tier)
    for index, kept in enumerate(tier_list.tiers):
        kept.position = index
    db.flush()


def reorder_tiers(db: Session, tier_list: TierList, tier_ids: Sequence[uuid.UUID]) -> None:
    """`tier_ids` must list every tier exactly once, top first."""
    by_id = {tier.id: tier for tier in tier_list.tiers}
    if len(tier_ids) != len(by_id) or set(tier_ids) != set(by_id):
        raise InvalidValueError("the order must list every tier of the list exactly once")
    for index, tier_id in enumerate(tier_ids):
        by_id[tier_id].position = index
    tier_list.tiers.sort(key=lambda tier: tier.position)
    db.flush()


# --- placements ----------------------------------------------------------------------------


def layout_of(tier_list: TierList) -> placement.Layout:
    """Tier id (None for a RANKING) → ENTRY ids in order; every tier is present."""
    layout: placement.Layout = {tier.id: [] for tier in tier_list.tiers}
    if tier_list.kind is TierListKind.RANKING:
        layout[None] = []
    for item in sorted(tier_list.placements, key=lambda p: p.position):
        layout.setdefault(item.tier_id, []).append(item.entry_id)
    return layout


def place(
    db: Session,
    tier_list: TierList,
    entry_id: uuid.UUID,
    tier_id: uuid.UUID | None,
    position: int,
) -> None:
    """Put an ENTRY (on the list or from the tray) into a tier (None on a RANKING) at
    `position`; later tiles shift down, the tier it left closes its gap."""
    if tier_list.kind is TierListKind.RANKING and tier_id is not None:
        raise InvalidValueError("a ranking has no tiers")
    if tier_list.kind is TierListKind.TIER_LIST and (
        tier_id is None or get_tier(tier_list, tier_id) is None
    ):
        raise InvalidValueError("unknown tier")
    entry = db.get(Entry, entry_id, options=[joinedload(Entry.work)])
    if entry is None:
        raise InvalidValueError("unknown entry")
    if entry.work.medium is not tier_list.medium:
        raise InvalidValueError(f"the list is for {tier_list.medium.value} entries")
    _apply(db, tier_list, placement.move(layout_of(tier_list), entry_id, tier_id, position))


def unplace(db: Session, tier_list: TierList, entry_id: uuid.UUID) -> bool:
    """Take an ENTRY off the list (back to the tray). False if it wasn't on it."""
    if not any(p.entry_id == entry_id for p in tier_list.placements):
        return False
    _apply(db, tier_list, placement.remove(layout_of(tier_list), entry_id))
    return True


def _apply(db: Session, tier_list: TierList, layout: placement.Layout) -> None:
    existing = {item.entry_id: item for item in tier_list.placements}
    wanted: set[uuid.UUID] = set()
    for tier_id, entry_ids in layout.items():
        for index, entry_id in enumerate(entry_ids):
            wanted.add(entry_id)
            item = existing.get(entry_id)
            if item is None:
                tier_list.placements.append(
                    Placement(entry_id=entry_id, tier_id=tier_id, position=index)
                )
            elif (item.tier_id, item.position) != (tier_id, index):
                item.tier_id, item.position = tier_id, index
    for entry_id, item in existing.items():
        if entry_id not in wanted:
            tier_list.placements.remove(item)
    db.flush()


# --- tiles and candidates ------------------------------------------------------------------


def release_year(work: Work) -> int | None:
    if work.release_date is None or work.release_precision is DatePrecision.UNKNOWN:
        return None
    return work.release_date.year


def load_tiles(db: Session, entry_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Tile]:
    """Tiles for the given ENTRIES in three queries."""
    ids = list(entry_ids)
    if not ids:
        return {}
    entries = db.scalars(select(Entry).where(Entry.id.in_(ids)).options(joinedload(Entry.work)))
    return _tiles(db, list(entries.unique()))


def candidates(db: Session, tier_list: TierList) -> list[Tile]:
    """ENTRIES of the list's MEDIUM in its scope and not on the list, by title."""
    scope = scope_of(tier_list)
    placed = {item.entry_id for item in tier_list.placements}
    query = (
        select(Entry)
        .join(Work, Work.id == Entry.work_id)
        .where(Work.medium == tier_list.medium)
        .options(joinedload(Entry.work), selectinload(Entry.sessions))
    )
    matching = [
        entry
        for entry in db.scalars(query).unique()
        if entry.id not in placed and in_scope(_facts(entry), scope)
    ]
    tiles = _tiles(db, matching)
    return sorted(tiles.values(), key=lambda tile: (tile.title.casefold(), tile.year or 0))


def _facts(entry: Entry) -> CandidateFacts:
    return CandidateFacts(
        status=latest_session(entry.sessions).status,
        period_ids=frozenset(s.period_id for s in entry.sessions if s.period_id is not None),
        release_year=release_year(entry.work),
    )


def _tiles(db: Session, entries: Sequence[Entry]) -> dict[uuid.UUID, Tile]:
    if not entries:
        return {}
    preferences = load_preferences(db)
    current = select(Cover.entry_id, Cover.derivative_key).where(
        Cover.entry_id.in_([entry.id for entry in entries]),
        Cover.current.is_(True),
        Cover.rejected.is_(False),
    )
    covers: dict[uuid.UUID, str | None] = {row[0]: row[1] for row in db.execute(current)}
    return {
        entry.id: Tile(
            entry_id=entry.id,
            title=display_title(entry.work.original_title, entry.work.polish_title, preferences),
            year=release_year(entry.work),
            cover_key=covers.get(entry.id),
        )
        for entry in entries
    }
