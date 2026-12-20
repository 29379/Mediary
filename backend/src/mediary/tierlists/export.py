"""Write a TIER LIST / RANKING as a PNG into data/exports/ (run as a job: it reads and
draws every tile). Tiles are the current covers' `tile` derivatives, else a TITLE TILE."""

import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PIL import Image
from sqlalchemy.orm import Session, sessionmaker

from mediary.covers.storage import CoverStore
from mediary.covers.title_tile import render_title_tile
from mediary.db.base import utcnow
from mediary.export.files import FileKind, StoredFile, describe
from mediary.export.full_export import exports_dir
from mediary.library.media import load_media_settings
from mediary.tierlists import service
from mediary.tierlists.models import TierListKind
from mediary.tierlists.render import ExportList, ExportRow, encode_png, render
from mediary.tierlists.service import Tile
from mediary.tierlists.settings import load_tierlist_settings

PREFIX = "tierlist-"
PNG_FILES = FileKind(prefix=PREFIX, suffix=".png")


class NotFoundError(LookupError):
    pass


@dataclass(frozen=True)
class RowSnapshot:
    label: str | None
    colour: str | None
    tiles: tuple[Tile, ...]


@dataclass(frozen=True)
class ListSnapshot:
    name: str
    ranked: bool
    tile_size: tuple[int, int]
    rows: tuple[RowSnapshot, ...]


def snapshot(db: Session, list_id: uuid.UUID) -> ListSnapshot:
    """The list as plain data (no DB objects), so drawing happens outside the transaction."""
    tier_list = service.get_tier_list(db, list_id)
    if tier_list is None:
        raise NotFoundError("tier list not found")
    layout = service.layout_of(tier_list)
    tiles = service.load_tiles(db, [e for ids in layout.values() for e in ids])
    ranked = tier_list.kind is TierListKind.RANKING
    rows: tuple[RowSnapshot, ...]
    if ranked:
        rows = (RowSnapshot(None, None, tuple(tiles[e] for e in layout.get(None, []))),)
    else:
        rows = tuple(
            RowSnapshot(tier.label, tier.colour, tuple(tiles[e] for e in layout[tier.id]))
            for tier in tier_list.tiers
        )
    size = load_media_settings()[tier_list.medium].cover_sizes.tile
    return ListSnapshot(tier_list.name, ranked, size, rows)


def tile_image(tile: Tile, store: CoverStore, size: tuple[int, int]) -> Image.Image:
    if tile.cover_key is not None:
        path = store.derivative_path("tile", tile.cover_key)
        if path.is_file():
            with Image.open(path, formats=["WEBP"]) as image:  # our own derivative
                return image.convert("RGB")
    return render_title_tile(tile.title, tile.year, size)


def to_export_list(snap: ListSnapshot, store: CoverStore) -> ExportList:
    rows = tuple(
        ExportRow(
            row.label, row.colour, tuple(tile_image(t, store, snap.tile_size) for t in row.tiles)
        )
        for row in snap.rows
    )
    return ExportList(snap.name, snap.ranked, snap.tile_size, rows)


def slug(name: str) -> str:
    """An ASCII file-name part from the list's name ("Best of 2024" → "best-of-2024")."""
    ascii_name = unicodedata.normalize("NFKD", name.replace("ł", "l").replace("Ł", "L"))
    ascii_name = ascii_name.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")[:40] or "list"


def write_png(
    sessions: sessionmaker[Session],
    data_dir: Path,
    list_id: uuid.UUID,
    keep: int,
    now: datetime | None = None,
) -> StoredFile:
    """Render the list, write `data/exports/tierlist-<slug>-<time>.png` and keep that list's
    newest `keep` PNGs (K.12)."""
    with sessions() as db:
        snap = snapshot(db, list_id)
    image = render(
        to_export_list(snap, CoverStore.for_data_dir(data_dir)), load_tierlist_settings().export
    )
    folder = exports_dir(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    files = FileKind(f"{PREFIX}{slug(snap.name)}-", ".png")
    target = files.new_path(folder, now or utcnow())
    partial = target.with_name(target.name + ".part")
    partial.write_bytes(encode_png(image))
    partial.replace(target)
    files.prune(folder, keep)
    return describe(target)


def list_pngs(data_dir: Path) -> list[StoredFile]:
    return PNG_FILES.list(exports_dir(data_dir))


def find_png(data_dir: Path, name: str) -> Path | None:
    return PNG_FILES.find(exports_dir(data_dir), name)
