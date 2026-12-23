"""Card snapshots (design tree Q6g): what a PICK PARTY shows of a work, frozen in memory.

A card holds the cover image bytes (the local COVER's `tile` derivative, a new work's first
SOURCE image through the safe download, else a TITLE TILE), the titles, year, LENGTH, genres and
a short description. Nothing else from the library is copied: no notes, ratings or IDs reach a
card's public fields. `entry_id` / `new_work` stay on the server (finish uses them).
"""

import enum
import io
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from PIL import Image, ImageOps
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from mediary.covers.models import Cover
from mediary.covers.settings import StorageSettings
from mediary.covers.storage import CoverStore, CoverStoreError, decode_image, encode_webp
from mediary.covers.title_tile import render_title_tile
from mediary.library.enums import DatePrecision, Medium
from mediary.library.listing import excerpt
from mediary.library.media import load_media_settings
from mediary.library.models import Entry, Work
from mediary.preferences.service import Preferences, display_title
from mediary.sorting.score import length_from_hours

IMAGE_TYPE = "image/webp"
IMAGE_QUALITY = 82


class Choice(enum.StrEnum):
    """What happens to a new work when the party finishes."""

    ONE_TIME = "one_time"  # never written to the database
    ADD_TO_BACKLOG = "add_to_backlog"  # a Backlog ENTRY with its PRIORITY


@dataclass(frozen=True)
class NewWork:
    """A work found by search, not in the library; kept until finish decides about it."""

    title: str
    polish_title: str | None
    release_date: date | None
    release_precision: DatePrecision
    external_ids: Mapping[str, str]
    choice: Choice
    priority: int | None  # required for ADD_TO_BACKLOG


@dataclass(frozen=True)
class Card:
    item_id: str
    title: str
    polish_title: str | None
    year: int | None
    length: float | None  # in the MEDIUM's length unit
    length_unit: str
    genres: tuple[str, ...]
    description: str | None
    image: bytes  # WebP at the MEDIUM's tile size
    # Server-side only (never in a guest response):
    entry_id: uuid.UUID | None = None
    new_work: NewWork | None = None


@dataclass(frozen=True)
class FetchedWork:
    """What the SOURCES say about a new work (through the HTTP cache) and its first image."""

    genres: tuple[str, ...] = ()
    description: str | None = None
    length_hours: float | None = None
    image: bytes | None = None  # raw downloaded bytes, decoded safely here


# medium, title, external IDs -> what the SOURCES give
type Fetcher = Callable[[Medium, str, Mapping[str, str]], FetchedWork]


def new_item_id() -> str:
    return uuid.uuid4().hex[:12]


def genres_of(details: Mapping[str, Any], limit: int) -> tuple[str, ...]:
    value = details.get("genres")
    if not isinstance(value, list):
        return ()
    return tuple(str(name) for name in value if isinstance(name, str) and name.strip())[:limit]


def description_of(value: object, limit: int) -> str | None:
    return excerpt(value, limit) if isinstance(value, str) and value.strip() else None


def tile_from_bytes(data: bytes, size: tuple[int, int], storage: StorageSettings) -> bytes:
    """A downloaded image (hostile bytes: decoded with the format list and pixel cap) cut to
    the MEDIUM's tile ratio around the centre and encoded as WebP."""
    image, _ = decode_image(data, storage)
    return encode_webp(ImageOps.fit(image, size, Image.Resampling.LANCZOS), IMAGE_QUALITY)


def title_tile(title: str, year: int | None, size: tuple[int, int]) -> bytes:
    return encode_webp(render_title_tile(title, year, size), IMAGE_QUALITY)


def _year(day: date | None, precision: DatePrecision) -> int | None:
    return day.year if day is not None and precision is not DatePrecision.UNKNOWN else None


def entry_cards(
    db: Session,
    store: CoverStore,
    medium: Medium,
    entry_ids: Sequence[uuid.UUID],
    preferences: Preferences,
    *,
    max_genres: int,
    description_chars: int,
) -> list[Card]:
    """Cards for library ENTRIES of `medium`, in the order given. Raises `LookupError` for an
    unknown ENTRY or one of another MEDIUM."""
    entries = {
        e.id: e
        for e in db.scalars(
            select(Entry).options(joinedload(Entry.work)).where(Entry.id.in_(entry_ids))
        ).unique()
    }
    covers: dict[uuid.UUID, str | None] = dict(
        db.execute(
            select(Cover.entry_id, Cover.derivative_key).where(
                Cover.entry_id.in_(entry_ids), Cover.current.is_(True), Cover.rejected.is_(False)
            )
        ).all()
    )
    settings = load_media_settings()[medium]
    cards: list[Card] = []
    for entry_id in entry_ids:
        entry = entries.get(entry_id)
        if entry is None or entry.work.medium is not medium:
            raise LookupError(f"no {medium.value} entry {entry_id}")
        work: Work = entry.work
        year = _year(work.release_date, work.release_precision)
        title = display_title(work.original_title, work.polish_title, preferences)
        key = covers.get(entry_id)
        image = _own_tile(store, key) if key else None
        cards.append(
            Card(
                item_id=new_item_id(),
                title=work.original_title,
                polish_title=work.polish_title,
                year=year,
                length=work.length,
                length_unit=settings.length_unit,
                genres=genres_of(work.details or {}, max_genres),
                description=description_of(
                    (work.details or {}).get("description"), description_chars
                ),
                image=image or title_tile(title, year, settings.cover_sizes.tile),
                entry_id=entry_id,
            )
        )
    return cards


def _own_tile(store: CoverStore, key: str) -> bytes | None:
    path = store.derivative_path("tile", key)
    return path.read_bytes() if path.is_file() else None


def new_work_card(
    medium: Medium,
    work: NewWork,
    fetched: FetchedWork,
    storage: StorageSettings,
    *,
    max_genres: int,
    description_chars: int,
) -> Card:
    """A card for a work found by search; its image is cut from the fetched bytes in memory."""
    settings = load_media_settings()[medium]
    size = settings.cover_sizes.tile
    year = _year(work.release_date, work.release_precision)
    image: bytes | None = None
    if fetched.image is not None:
        try:
            image = tile_from_bytes(fetched.image, size, storage)
        except CoverStoreError:
            image = None
    length = length_from_hours(fetched.length_hours, settings) if fetched.length_hours else None
    return Card(
        item_id=new_item_id(),
        title=work.title,
        polish_title=work.polish_title,
        year=year,
        length=length,
        length_unit=settings.length_unit,
        genres=fetched.genres[:max_genres],
        description=description_of(fetched.description, description_chars),
        image=image or title_tile(work.title, year, size),
        new_work=work,
    )


def card_png_tile(card: Card) -> Image.Image:
    """The card's image as an RGB Pillow image (our own WebP bytes)."""
    with Image.open(io.BytesIO(card.image), formats=["WEBP"]) as image:
        return image.convert("RGB")
