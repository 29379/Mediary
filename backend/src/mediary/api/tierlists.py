"""TIER LIST and RANKING routes (thin; logic in mediary.tierlists). Every change returns the
whole list. The PNG export runs as a job and lands in data/exports/."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, sessionmaker

from mediary.api.deps import Db, Jobs
from mediary.api.imports import JobStarted
from mediary.config import Settings
from mediary.covers.service import derivative_url
from mediary.export import StoredFile
from mediary.jobs import JobContext
from mediary.library.enums import Medium
from mediary.library.listing import title_tile_url
from mediary.tierlists import export, service
from mediary.tierlists.models import Placement, Tier, TierList, TierListKind
from mediary.tierlists.scope import TierScope
from mediary.tierlists.service import TierSpec, Tile
from mediary.tierlists.settings import Colour

router = APIRouter(prefix="/api/tier-lists", tags=["tier lists"])

Label = Annotated[str, Field(min_length=1, max_length=40)]
Name = Annotated[str, Field(min_length=1, max_length=200)]


class TierIn(BaseModel):
    label: Label
    colour: Colour


class TierPatch(BaseModel):
    label: Label | None = None
    colour: Colour | None = None


class TierOut(BaseModel):
    id: uuid.UUID
    label: str
    colour: str
    position: int


class TierListIn(BaseModel):
    name: Name
    medium: Medium
    kind: TierListKind = TierListKind.TIER_LIST
    scope: TierScope = TierScope()
    tiers: list[TierIn] | None = None  # None = the default tiers (none on a RANKING)


class TierListPatch(BaseModel):
    name: Name | None = None
    scope: TierScope | None = None


class TierListSummaryOut(BaseModel):
    id: uuid.UUID
    name: str
    medium: Medium
    kind: TierListKind
    placed: int


class TierTileOut(BaseModel):
    entry_id: uuid.UUID
    title: str
    year: int | None
    tile_url: str
    generated: bool  # a TITLE TILE (the entry has no cover)


class PlacementOut(TierTileOut):
    tier_id: uuid.UUID | None  # None on a RANKING
    position: int  # within the tier; the rank - 1 on a RANKING


class TierListOut(BaseModel):
    id: uuid.UUID
    name: str
    medium: Medium
    kind: TierListKind
    scope: TierScope
    tiers: list[TierOut]
    placements: list[PlacementOut]  # by tier order, then position


class PlaceIn(BaseModel):
    tier_id: uuid.UUID | None = None  # required on a TIER LIST; none on a RANKING
    position: int | None = Field(default=None, ge=0)  # None = last


class TierOrderIn(BaseModel):
    tier_ids: list[uuid.UUID]  # every tier exactly once, top first


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def _tile_out(tile: Tile, medium: Medium) -> TierTileOut:
    if tile.cover_key is not None:
        url, generated = derivative_url("tile", tile.cover_key), False
    else:
        url, generated = title_tile_url(tile.title, tile.year, medium, "tile"), True
    return TierTileOut(
        entry_id=tile.entry_id, title=tile.title, year=tile.year, tile_url=url, generated=generated
    )


def _list_out(db: Session, tier_list: TierList) -> TierListOut:
    tier_order: dict[uuid.UUID | None, int] = {t.id: t.position for t in tier_list.tiers}
    ordered: list[Placement] = sorted(
        tier_list.placements,
        key=lambda p: (tier_order.get(p.tier_id, 0), p.position),
    )
    tiles = service.load_tiles(db, [p.entry_id for p in ordered])
    return TierListOut(
        id=tier_list.id,
        name=tier_list.name,
        medium=tier_list.medium,
        kind=tier_list.kind,
        scope=service.scope_of(tier_list),
        tiers=[_tier_out(tier) for tier in tier_list.tiers],
        placements=[
            PlacementOut(
                **_tile_out(tiles[p.entry_id], tier_list.medium).model_dump(),
                tier_id=p.tier_id,
                position=p.position,
            )
            for p in ordered
        ],
    )


def _tier_out(tier: Tier) -> TierOut:
    return TierOut(id=tier.id, label=tier.label, colour=tier.colour, position=tier.position)


def _list_or_404(db: Db, list_id: uuid.UUID) -> TierList:
    tier_list = service.get_tier_list(db, list_id)
    if tier_list is None:
        raise HTTPException(404, "tier list not found")
    return tier_list


def _tier_or_404(tier_list: TierList, tier_id: uuid.UUID) -> Tier:
    tier = service.get_tier(tier_list, tier_id)
    if tier is None:
        raise HTTPException(404, "tier not found")
    return tier


def _invalid(error: service.InvalidValueError) -> HTTPException:
    return HTTPException(422, str(error))


# --- exported PNGs (before /{list_id}, which would take "exports" as an id) -------------


@router.get("/exports")
def list_exports(request: Request) -> list[StoredFile]:
    """Exported tier-list PNGs in data/exports/, newest first."""
    return export.list_pngs(_settings(request).data_dir)


@router.get("/exports/{name}", response_class=FileResponse)
def download_export(name: str, request: Request) -> FileResponse:
    path = export.find_png(_settings(request).data_dir, name)
    if path is None:
        raise HTTPException(404, "no such export")
    return FileResponse(path, media_type="image/png", filename=path.name)


# --- lists ---------------------------------------------------------------------------------


@router.get("")
def list_tier_lists(db: Db, medium: Medium | None = None) -> list[TierListSummaryOut]:
    return [
        TierListSummaryOut(
            id=tier_list.id,
            name=tier_list.name,
            medium=tier_list.medium,
            kind=tier_list.kind,
            placed=len(tier_list.placements),
        )
        for tier_list in service.list_tier_lists(db, medium)
    ]


@router.post("", status_code=201)
def create_tier_list(body: TierListIn, db: Db) -> TierListOut:
    tiers = None if body.tiers is None else [TierSpec(t.label, t.colour) for t in body.tiers]
    try:
        tier_list = service.create_tier_list(
            db, name=body.name, medium=body.medium, kind=body.kind, scope=body.scope, tiers=tiers
        )
    except service.InvalidValueError as error:
        raise _invalid(error) from error
    return _list_out(db, tier_list)


@router.get("/{list_id}")
def get_tier_list(list_id: uuid.UUID, db: Db) -> TierListOut:
    return _list_out(db, _list_or_404(db, list_id))


@router.patch("/{list_id}")
def update_tier_list(list_id: uuid.UUID, body: TierListPatch, db: Db) -> TierListOut:
    tier_list = _list_or_404(db, list_id)
    service.update_tier_list(db, tier_list, name=body.name, scope=body.scope)
    return _list_out(db, tier_list)


@router.delete("/{list_id}", status_code=204)
def delete_tier_list(list_id: uuid.UUID, db: Db) -> Response:
    service.delete_tier_list(db, _list_or_404(db, list_id))
    return Response(status_code=204)


@router.get("/{list_id}/candidates")
def candidates(list_id: uuid.UUID, db: Db) -> list[TierTileOut]:
    """ENTRIES of the list's MEDIUM in its scope and not yet on it (the tray), by title."""
    tier_list = _list_or_404(db, list_id)
    return [_tile_out(tile, tier_list.medium) for tile in service.candidates(db, tier_list)]


# --- tiers ---------------------------------------------------------------------------------


@router.post("/{list_id}/tiers", status_code=201)
def add_tier(list_id: uuid.UUID, body: TierIn, db: Db) -> TierListOut:
    """A new tier at the bottom (TIER LISTS only)."""
    tier_list = _list_or_404(db, list_id)
    try:
        service.add_tier(db, tier_list, TierSpec(body.label, body.colour))
    except service.InvalidValueError as error:
        raise _invalid(error) from error
    return _list_out(db, tier_list)


@router.put("/{list_id}/tiers/order")
def reorder_tiers(list_id: uuid.UUID, body: TierOrderIn, db: Db) -> TierListOut:
    tier_list = _list_or_404(db, list_id)
    try:
        service.reorder_tiers(db, tier_list, body.tier_ids)
    except service.InvalidValueError as error:
        raise _invalid(error) from error
    return _list_out(db, tier_list)


@router.patch("/{list_id}/tiers/{tier_id}")
def update_tier(list_id: uuid.UUID, tier_id: uuid.UUID, body: TierPatch, db: Db) -> TierListOut:
    tier_list = _list_or_404(db, list_id)
    service.update_tier(db, _tier_or_404(tier_list, tier_id), label=body.label, colour=body.colour)
    return _list_out(db, tier_list)


@router.delete("/{list_id}/tiers/{tier_id}")
def delete_tier(list_id: uuid.UUID, tier_id: uuid.UUID, db: Db) -> TierListOut:
    """Remove a tier; its tiles go back to the candidate tray."""
    tier_list = _list_or_404(db, list_id)
    service.delete_tier(db, tier_list, _tier_or_404(tier_list, tier_id))
    return _list_out(db, tier_list)


# --- placements ----------------------------------------------------------------------------


@router.put("/{list_id}/placements/{entry_id}")
def place(list_id: uuid.UUID, entry_id: uuid.UUID, body: PlaceIn, db: Db) -> TierListOut:
    """Place an ENTRY, or move it within / between tiers: it is inserted at `position`
    (last when omitted) and the other tiles keep their order."""
    tier_list = _list_or_404(db, list_id)
    position = body.position if body.position is not None else len(tier_list.placements)
    try:
        service.place(db, tier_list, entry_id, body.tier_id, position)
    except service.InvalidValueError as error:
        raise _invalid(error) from error
    return _list_out(db, tier_list)


@router.delete("/{list_id}/placements/{entry_id}")
def unplace(list_id: uuid.UUID, entry_id: uuid.UUID, db: Db) -> TierListOut:
    """Take an ENTRY off the list (back to the tray)."""
    tier_list = _list_or_404(db, list_id)
    if not service.unplace(db, tier_list, entry_id):
        raise HTTPException(404, "the entry is not on this list")
    return _list_out(db, tier_list)


# --- export --------------------------------------------------------------------------------


@router.post("/{list_id}/export", status_code=status.HTTP_202_ACCEPTED)
def export_png(list_id: uuid.UUID, request: Request, db: Db, jobs: Jobs) -> JobStarted:
    """Render the list as a PNG into data/exports/ (a job). Its result has the file `name`,
    `size` and the download `url`."""
    _list_or_404(db, list_id)
    sessions: sessionmaker[Session] = request.app.state.sessions
    settings = _settings(request)

    def run(_: JobContext) -> dict[str, Any]:
        stored = export.write_png(sessions, settings.data_dir, list_id, settings.exports.keep)
        return {
            "name": stored.name,
            "size": stored.size,
            "url": f"{router.prefix}/exports/{stored.name}",
        }

    return JobStarted(job_id=jobs.submit("tierlist:export", run))
