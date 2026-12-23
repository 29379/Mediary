"""The Wanted listing (stage 31; thin, logic in mediary.library.wanted): every want line with
its ENTRY's cover, title, PLATFORM, format, DRM-free flag and PRIORITY."""

import uuid

from fastapi import APIRouter
from pydantic import BaseModel

from mediary.api.deps import Db
from mediary.api.entries import CoverUrlsOut
from mediary.library.enums import CopyFormat, Medium, PlatformKind
from mediary.library.wanted import WantedSort, list_wanted

router = APIRouter(prefix="/api/wanted", tags=["wanted"])


class WantedOut(BaseModel):
    line_id: uuid.UUID
    entry_id: uuid.UUID
    medium: Medium
    title: str  # by the title-language preference
    release_year: int | None
    cover: CoverUrlsOut
    platform_id: uuid.UUID
    platform_name: str
    platform_kind: PlatformKind
    format: CopyFormat | None  # None = "Either"
    drm_free: bool
    priority: int | None


@router.get("")
def get_wanted(
    db: Db,
    medium: Medium | None = None,
    platform_id: uuid.UUID | None = None,
    format: CopyFormat | None = None,
    drm_free: bool | None = None,
    sort: WantedSort = WantedSort.PRIORITY,
) -> list[WantedOut]:
    """Every want line, filtered by MEDIUM, PLATFORM, format (an "Either" line matches both)
    and DRM-free, sorted by PRIORITY (1 first, none last) or title. A fixed number of
    queries."""
    rows = list_wanted(
        db, medium=medium, platform_id=platform_id, fmt=format, drm_free=drm_free, sort=sort
    )
    return [
        WantedOut(
            line_id=r.line_id,
            entry_id=r.entry_id,
            medium=r.medium,
            title=r.title,
            release_year=r.release_year,
            cover=CoverUrlsOut(thumb=r.cover.thumb, tile=r.cover.tile, generated=r.cover.generated),
            platform_id=r.platform_id,
            platform_name=r.platform_name,
            platform_kind=r.platform_kind,
            format=r.format,
            drm_free=r.drm_free,
            priority=r.priority,
        )
        for r in rows
    ]
