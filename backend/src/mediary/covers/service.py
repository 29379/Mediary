"""COVER operations on one ENTRY: add an image, re-crop, reject, accept, choose (README §8).

Functions change the database session they are given (the caller commits) and write files
through `CoverStore`. Nothing here reaches the network; `pipeline.py` does the fetching.
"""

import uuid
from collections.abc import Iterable, Sequence
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from mediary.covers.autocrop import Box, centre_box, decide_crop, ratio_matches
from mediary.covers.enums import CropMethod
from mediary.covers.models import Cover, set_current
from mediary.covers.settings import CoverSettings, load_cover_settings
from mediary.covers.storage import CoverStore, CoverStoreError, DerivativeKind
from mediary.friends.models import FriendWorkRow
from mediary.library.enums import Medium
from mediary.library.media import MediumSettings, load_media_settings
from mediary.library.models import Entry, Work

FILES_URL = "/api/covers/files"


class NotFoundError(LookupError):
    """No such ENTRY or COVER (or the cover belongs to another entry)."""


class InvalidCropError(ValueError):
    """A manual crop box outside the image or off the MEDIUM's ratio."""


def derivative_url(kind: DerivativeKind, key: str) -> str:
    return f"{FILES_URL}/{kind}/{key}.webp"


def original_url(cover_id: uuid.UUID) -> str:
    return f"/api/covers/{cover_id}/original"


def medium_settings(entry: Entry) -> MediumSettings:
    return load_media_settings()[entry.work.medium]


def load_entry(db: Session, entry_id: uuid.UUID) -> Entry:
    entry = db.scalars(
        select(Entry).where(Entry.id == entry_id).options(selectinload(Entry.work))
    ).one_or_none()
    if entry is None:
        raise NotFoundError("entry not found")
    return entry


def entry_covers(db: Session, entry_id: uuid.UUID) -> list[Cover]:
    """Every COVER the entry has had, oldest first."""
    return list(
        db.scalars(
            select(Cover)
            .where(Cover.entry_id == entry_id)
            .order_by(Cover.fetched_at, Cover.created_at)
        )
    )


def find_cover(covers: Sequence[Cover], cover_id: uuid.UUID | None) -> Cover:
    """The cover with `cover_id`, or the current one when it is None."""
    found = next(
        (c for c in covers if (c.id == cover_id if cover_id is not None else c.current)), None
    )
    if found is None:
        raise NotFoundError("cover not found" if cover_id is not None else "no current cover")
    return found


def add_image(
    db: Session,
    store: CoverStore,
    entry: Entry,
    covers: list[Cover],
    data: bytes,
    *,
    source: str,
    url: str | None,
    settings: CoverSettings | None = None,
    check: bool = False,
) -> Cover:
    """Store `data` as the entry's new current COVER, auto-cropped to the MEDIUM's ratio.
    `check` puts it in COVERS TO CHECK whatever the crop decided (a screenshot-like kind).

    The same bytes as an earlier cover make that cover current again. `covers` is the entry's
    cover list; the new cover is appended to it. Raises CoverStoreError for unreadable bytes.
    """
    settings = settings or load_cover_settings()
    _check_size(data, settings)
    original = store.save_original(data)
    existing = next((c for c in covers if c.original_hash == original.hash), None)
    if existing is not None:
        set_current(covers, existing)
        return existing
    medium = medium_settings(entry)
    image = store.open_original(original.file_name)
    decision = decide_crop(image, medium.cover_ratio, settings.autocrop)
    cover = Cover(
        entry_id=entry.id,
        source=source,
        url=url,
        original_hash=original.hash,
        original_file=original.file_name,
        width=original.width,
        height=original.height,
        crop_box=None if decision.method is CropMethod.NONE else list(decision.box),
        method=decision.method,
        score=decision.confidence,
        derivative_key=store.write_derivatives(image, decision.box, medium.cover_sizes),
        to_check=decision.needs_check or check,
    )
    db.add(cover)
    covers.append(cover)
    set_current(covers, cover)
    return cover


def add_prepared_image(
    db: Session,
    store: CoverStore,
    entry: Entry,
    covers: list[Cover],
    data: bytes,
    *,
    source: str,
    settings: CoverSettings | None = None,
) -> Cover | None:
    """Store an image that is already cropped by hand (e.g. the spreadsheet's covers).

    Returns the new cover, or None when the entry already has these bytes (left untouched, so a
    rejected one stays rejected). The new cover becomes current unless the user already chose a
    cover from another source. An image off the MEDIUM's ratio is centre-cropped and flagged.
    """
    settings = settings or load_cover_settings()
    _check_size(data, settings)
    original = store.save_original(data)
    if any(c.original_hash == original.hash for c in covers):
        return None
    medium = medium_settings(entry)
    image = store.open_original(original.file_name)
    target = medium.cover_ratio[0] / medium.cover_ratio[1]
    fits = ratio_matches(image.width, image.height, target, settings.autocrop.ratio_tolerance)
    box = (0, 0, image.width, image.height) if fits else centre_box(*image.size, target)
    cover = Cover(
        entry_id=entry.id,
        source=source,
        url=None,
        original_hash=original.hash,
        original_file=original.file_name,
        width=original.width,
        height=original.height,
        crop_box=None if fits else list(box),
        method=CropMethod.MANUAL,
        score=None,
        derivative_key=store.write_derivatives(image, box, medium.cover_sizes),
        to_check=not fits,
    )
    db.add(cover)
    current = next((c for c in covers if c.current), None)
    covers.append(cover)
    if current is None or current.source == source:
        set_current(covers, cover)
    return cover


def validate_box(
    cover: Cover, box: Box, medium: MediumSettings, tolerance: float, max_zoom_out: float = 1.0
) -> None:
    """A manual box has the MEDIUM's ratio and overlaps the image. It may reach past the image
    (padding, round 4, K.3), up to `max_zoom_out` times the image's width and height."""
    left, top, right, bottom = box
    overlaps = left < right and top < bottom and left < cover.width and top < cover.height
    if not (overlaps and right > 0 and bottom > 0):
        raise InvalidCropError(f"the box must overlap the {cover.width}x{cover.height} image")
    if right - left > cover.width * max_zoom_out or bottom - top > cover.height * max_zoom_out:
        raise InvalidCropError(
            f"the box may be at most {max_zoom_out:g} times the image's width and height"
        )
    width, height = medium.cover_ratio
    if not ratio_matches(right - left, bottom - top, width / height, tolerance):
        raise InvalidCropError(f"the box must have the {width}:{height} ratio")


def recrop(
    store: CoverStore,
    entry: Entry,
    cover: Cover,
    box: Box | None,
    settings: CoverSettings | None = None,
) -> None:
    """Crop the stored original again: automatically (box None) or by hand (a box)."""
    settings = settings or load_cover_settings()
    medium = medium_settings(entry)
    image = store.open_original(cover.original_file)
    if box is None:
        decision = decide_crop(image, medium.cover_ratio, settings.autocrop)
        box = decision.box
        cover.crop_box = None if decision.method is CropMethod.NONE else list(box)
        cover.method = decision.method
        cover.score = decision.confidence
        cover.to_check = decision.needs_check
    else:
        pipeline = settings.pipeline
        validate_box(
            cover, box, medium, pipeline.manual_ratio_tolerance, pipeline.manual_max_zoom_out
        )
        cover.crop_box = list(box)
        cover.method = CropMethod.MANUAL
        cover.score = None
        cover.to_check = False
    cover.derivative_key = store.write_derivatives(image, box, medium.cover_sizes)


def reject(covers: list[Cover], cover: Cover) -> Cover | None:
    """Reject a cover; later re-fetches skip it. If it was current, the newest cover that is not
    rejected becomes current (or none). Returns the current cover afterwards."""
    cover.rejected = True
    cover.to_check = False
    if cover.current:
        cover.current = False
        fallback = next((c for c in reversed(covers) if not c.rejected), None)
        if fallback is not None:
            set_current(covers, fallback)
    return next((c for c in covers if c.current), None)


def clear_current(covers: Iterable[Cover]) -> None:
    """No cover is current: the TITLE TILE shows (stage 46). Nothing is rejected, so any
    earlier cover can be chosen again."""
    for cover in covers:
        cover.current = False
        cover.to_check = False


def entries_with_current_source(
    db: Session, source: str, medium: Medium | None = None
) -> list[tuple[uuid.UUID, str]]:
    """(entry id, title) of the entries whose current cover came from `source` and was not
    cropped by hand: what `mediary covers refetch --current-source` re-fetches (stage 46)."""
    query = (
        select(Entry.id, Work.original_title)
        .join(Cover, Cover.entry_id == Entry.id)
        .join(Work, Work.id == Entry.work_id)
        .where(Cover.current, Cover.source == source, Cover.method != CropMethod.MANUAL)
        .order_by(Work.original_title)
    )
    if medium is not None:
        query = query.where(Work.medium == medium)
    return [(entry_id, title) for entry_id, title in db.execute(query)]


def accept(cover: Cover) -> None:
    """The user checked the crop: it leaves COVERS TO CHECK."""
    cover.to_check = False


def covers_to_check(db: Session) -> list[Cover]:
    """COVERS TO CHECK: current covers the auto-crop was unsure about, oldest first."""
    return list(
        db.scalars(
            select(Cover)
            .where(Cover.to_check, Cover.current, ~Cover.rejected)
            .options(selectinload(Cover.entry).selectinload(Entry.work))
            .order_by(Cover.fetched_at)
        )
    )


def upload(
    sessions: sessionmaker[Session], store: CoverStore, entry_id: uuid.UUID, data: bytes
) -> uuid.UUID:
    """An uploaded or pasted image becomes the current cover (a job; raises on bad bytes)."""
    with sessions.begin() as db:
        entry = load_entry(db, entry_id)
        cover = add_image(
            db, store, entry, entry_covers(db, entry_id), data, source="upload", url=None
        )
        db.flush()
        return cover.id


def recrop_cover(
    sessions: sessionmaker[Session],
    store: CoverStore,
    entry_id: uuid.UUID,
    cover_id: uuid.UUID | None,
    box: Box | None,
) -> uuid.UUID:
    """Re-crop a cover (the current one by default) from its stored original (a job)."""
    with sessions.begin() as db:
        entry = load_entry(db, entry_id)
        cover = find_cover(entry_covers(db, entry_id), cover_id)
        recrop(store, entry, cover, box)
        return cover.id


def choose(db: Session, entry_id: uuid.UUID, cover_id: uuid.UUID) -> Cover:
    """Make an earlier cover of the entry current again (also un-rejects it)."""
    covers = entry_covers(db, entry_id)
    cover = find_cover(covers, cover_id)
    set_current(covers, cover)
    return cover


def _check_size(data: bytes, settings: CoverSettings) -> None:
    if not data:
        raise CoverStoreError("the image is empty")
    if len(data) > settings.pipeline.max_image_bytes:
        raise CoverStoreError(f"the image is larger than {settings.pipeline.max_image_bytes} bytes")


def store_unattached(
    store: CoverStore, data: bytes, medium: Medium, settings: CoverSettings | None = None
) -> tuple[str, str]:
    """Store an image for a WORK that has no ENTRY of mine (a friend's, stage 41): the
    original and auto-cropped derivatives; returns (original file, derivative key). Raises
    CoverStoreError for unusable bytes."""
    settings = settings or load_cover_settings()
    _check_size(data, settings)
    original = store.save_original(data)
    sizes = load_media_settings()[medium]
    image = store.open_original(original.file_name)
    decision = decide_crop(image, sizes.cover_ratio, settings.autocrop)
    return original.file_name, store.write_derivatives(image, decision.box, sizes.cover_sizes)


def used_cover_files(db: Session) -> tuple[set[str], set[str]]:
    """(originals, derivative keys) any COVER row or any friend's WORK uses (stage 41)."""
    rows = db.execute(select(Cover.original_file, Cover.derivative_key)).all()
    friend_rows = db.execute(
        select(FriendWorkRow.cover_original, FriendWorkRow.cover_key).where(
            FriendWorkRow.cover_key.is_not(None)
        )
    ).all()
    originals = {o for o, _ in rows} | {o for o, _ in friend_rows if o is not None}
    keys = {k for _, k in rows if k is not None} | {k for _, k in friend_rows if k is not None}
    return originals, keys


def prune_cover_files(db: Session, store: CoverStore, *, dry_run: bool) -> list[Path]:
    """Delete the cover files no COVER row and no friend's WORK uses any more (K.4, stage
    41); returns them. Every row counts, rejected ones too (their originals stay
    re-croppable). Run by hand (`mediary covers prune`): an older backup restored later may
    still point at files deleted here."""
    originals, keys = used_cover_files(db)
    unused = store.unused_files(originals, keys)
    if not dry_run:
        for path in unused:
            path.unlink(missing_ok=True)
    return unused
