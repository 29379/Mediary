"""WANT lines and the Wanted listing (stage 31, ADR-0004; README §5).

A want line is ENTRY + PLATFORM + physical | digital, like a COPY. No lines = not wanted;
"either" = two lines. Lines follow the COPY rules: only a PLATFORM of the ENTRY's MEDIUM (never
hardware), and a PLATFORM that implies a format sets it. Functions flush; the caller commits.
"""

import uuid
from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from mediary.covers.models import Cover
from mediary.covers.service import derivative_url
from mediary.library.enums import CopyFormat, Medium, PlatformKind
from mediary.library.listing import CoverUrls, title_tile_url
from mediary.library.models import Entry, Platform, WantLine, Work
from mediary.library.service import NotFoundError, platform_for
from mediary.preferences.service import display_title, load_preferences


class WantLineExistsError(ValueError):
    """The ENTRY already wants this PLATFORM in this format (unique per ENTRY + PLATFORM +
    format)."""


class WantedSort(StrEnum):
    PRIORITY = "priority"  # 1 first, no PRIORITY last, then title
    TITLE = "title"


def get_want_line(db: Session, line_id: uuid.UUID) -> WantLine:
    line = db.get(WantLine, line_id)
    if line is None:
        raise NotFoundError("want line not found")
    return line


def _check_free(
    db: Session, entry_id: uuid.UUID, platform: Platform, fmt: CopyFormat, own: uuid.UUID | None
) -> None:
    taken = db.scalar(
        select(WantLine.id).where(
            WantLine.entry_id == entry_id,
            WantLine.platform_id == platform.id,
            WantLine.format == fmt,
        )
    )
    if taken is not None and taken != own:
        raise WantLineExistsError(f"already wanted {fmt.value} on {platform.name}")


def add_want_line(db: Session, entry: Entry, platform_id: uuid.UUID, fmt: CopyFormat) -> WantLine:
    platform = platform_for(db, platform_id, entry.work.medium)
    fmt = platform.format or fmt
    _check_free(db, entry.id, platform, fmt, None)
    line = WantLine(entry=entry, platform=platform, format=fmt)
    db.add(line)
    db.flush()
    return line


def update_want_line(
    db: Session, line: WantLine, platform_id: uuid.UUID | None, fmt: CopyFormat | None
) -> WantLine:
    platform = (
        line.platform
        if platform_id is None
        else platform_for(db, platform_id, line.entry.work.medium)
    )
    new_format = platform.format or fmt or line.format
    _check_free(db, line.entry_id, platform, new_format, line.id)
    line.platform, line.format = platform, new_format
    db.flush()
    return line


def delete_want_line(db: Session, line: WantLine) -> None:
    db.delete(line)
    db.flush()


@dataclass(frozen=True)
class WantedRow:
    line_id: uuid.UUID
    entry_id: uuid.UUID
    medium: Medium
    title: str  # by the title-language preference
    release_year: int | None
    cover: CoverUrls
    platform_id: uuid.UUID
    platform_name: str
    platform_kind: PlatformKind
    format: CopyFormat
    drm_free: bool
    priority: int | None


def _cover(title: str, year: int | None, medium: Medium, key: str | None) -> CoverUrls:
    if key is not None:
        return CoverUrls(derivative_url("thumb", key), derivative_url("tile", key), False)
    return CoverUrls(
        title_tile_url(title, year, medium, "thumb"),
        title_tile_url(title, year, medium, "tile"),
        True,
    )


def list_wanted(
    db: Session,
    *,
    medium: Medium | None = None,
    platform_id: uuid.UUID | None = None,
    fmt: CopyFormat | None = None,
    drm_free: bool | None = None,
    sort: WantedSort = WantedSort.PRIORITY,
) -> list[WantedRow]:
    """Every want line with its ENTRY, filtered and sorted, in three queries (preferences, the
    lines with their entries, works and platforms, and the current covers)."""
    preferences = load_preferences(db)
    query = (
        select(WantLine, Entry, Work, Platform)
        .join(Entry, Entry.id == WantLine.entry_id)
        .join(Work, Work.id == Entry.work_id)
        .join(Platform, Platform.id == WantLine.platform_id)
    )
    if medium is not None:
        query = query.where(Work.medium == medium)
    if platform_id is not None:
        query = query.where(WantLine.platform_id == platform_id)
    if fmt is not None:
        query = query.where(WantLine.format == fmt)
    if drm_free is not None:
        query = query.where(Platform.drm_free.is_(drm_free))
    found = list(db.execute(query).all())
    entry_ids = {entry.id for _, entry, _, _ in found}
    covers: dict[uuid.UUID, str | None] = dict(
        db.execute(
            select(Cover.entry_id, Cover.derivative_key).where(
                Cover.entry_id.in_(entry_ids), Cover.current.is_(True), Cover.rejected.is_(False)
            )
        ).all()
    )
    rows: list[WantedRow] = []
    for line, entry, work, platform in found:
        title = display_title(work.original_title, work.polish_title, preferences)
        year = work.release_date.year if work.release_date else None
        rows.append(
            WantedRow(
                line_id=line.id,
                entry_id=entry.id,
                medium=work.medium,
                title=title,
                release_year=year,
                cover=_cover(title, year, work.medium, covers.get(entry.id)),
                platform_id=platform.id,
                platform_name=platform.name,
                platform_kind=platform.kind,
                format=line.format,
                drm_free=platform.drm_free,
                priority=entry.priority,
            )
        )

    def by_title(row: WantedRow) -> tuple[str, str]:
        return row.title.casefold(), row.platform_name.casefold()

    if sort is WantedSort.TITLE:
        return sorted(rows, key=by_title)
    return sorted(rows, key=lambda r: (r.priority is None, r.priority or 0, *by_title(r)))
