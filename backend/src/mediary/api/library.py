"""The library list and the reference data the UI needs: PERIODS, settings (PLATFORMS:
`api/platforms.py`)."""

import uuid
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from mediary.api.deps import Db
from mediary.api.entries import CoverUrlsOut, stars
from mediary.library import service
from mediary.library.enums import CopyFormat, DatePrecision, Medium, PeriodKind, Status
from mediary.library.listing import PolicyNotFoundError, load_library
from mediary.preferences.service import (
    Preferences,
    load_preferences,
    save_preferences,
    with_all_caps,
)
from mediary.sorting.policy import SortedItem, release_year

router = APIRouter(prefix="/api", tags=["library"])


class BreakdownOut(BaseModel):
    """How the PRIORITY SCORE came about (lower = sooner)."""

    est_hours: float
    length_estimated: bool  # the medium median stood in for an unknown LENGTH (`?`)
    priority: int
    priority_estimated: bool  # no PRIORITY: the default stood in
    owned: bool
    length_term: float
    priority_term: float
    owned_term: float
    total: float


class WantBriefOut(BaseModel):
    """A want line as the table shows it (stage 31)."""

    platform: str
    format: CopyFormat | None  # None = "Either" (any platform, any format)


class LibraryItemOut(BaseModel):
    entry_id: uuid.UUID
    work_id: uuid.UUID
    medium: Medium
    title: str  # by the title-language preference
    original_title: str
    polish_title: str | None
    release_date: date | None
    release_precision: DatePrecision
    release_year: int | None
    unreleased: bool
    length: float | None
    priority: int | None
    pin_position: int | None
    hidden_from_friends: bool = False  # VISIBILITY: left out of the FRIENDS FILE
    owned: bool
    want_lines: list[WantBriefOut]  # WANT; empty = not wanted
    tags: list[str]
    creators: list[str]  # film directors, game developers (`creator_detail`, media.toml)
    parts: int | None  # album tracks, TV episodes (`parts_detail`, media.toml)
    sections: int | None  # TV seasons (`sections_detail`, media.toml)
    # Stage 51 (ADR-0027): the session the row shows (its STATUS, and in one PERIOD that
    # PERIOD's latest) and the one an inline rating edit writes to.
    session_id: uuid.UUID
    rated_session_id: uuid.UUID
    progress: float | None  # the latest session's PROGRESS (in `progress_unit`, else LENGTH's)
    status: Status
    quality: float | None  # the shown rated session's, in stars
    enjoyment: float | None
    unsplit: bool
    finish_date: date | None
    platform: str | None  # the latest session's
    all_time: bool
    period_favourite: bool
    note_excerpt: str | None
    cover: CoverUrlsOut
    breakdown: BreakdownOut


class GroupOut(BaseModel):
    key: str
    label: str
    count: int
    items: list[LibraryItemOut]


class LibraryOut(BaseModel):
    medium: Medium | None
    policy_id: uuid.UUID | None  # None = the built-in default (run `mediary seed`)
    policy_name: str
    total: int
    groups: list[GroupOut]


class PeriodOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: PeriodKind
    start_date: date | None
    end_date: date | None


@router.get("/library", responses={404: {"description": "unknown view, policy or period"}})
def get_library(
    db: Db,
    medium: Medium | None = None,
    view: uuid.UUID | None = None,
    policy: uuid.UUID | None = None,
    period: uuid.UUID | None = None,
) -> LibraryOut:
    """The library sorted and grouped by a SORT POLICY: `policy` if given, else the VIEW's,
    else the MEDIUM's default, else the global one. Pinned items lead their group. `period`
    keeps the ENTRIES with a SESSION in that PERIOD, the Backlog and the ENTRIES with no PERIOD
    (ADR-0022)."""
    try:
        library = load_library(db, medium=medium, view_id=view, policy_id=policy, period_id=period)
    except PolicyNotFoundError as error:
        raise HTTPException(404, str(error)) from error

    def item_out(sorted_item: SortedItem) -> LibraryItemOut:
        item, breakdown = sorted_item.item, sorted_item.breakdown
        row = library.rows[item.entry_id]
        return LibraryItemOut(
            entry_id=item.entry_id,
            work_id=row.work_id,
            medium=item.medium,
            title=item.title,
            original_title=row.original_title,
            polish_title=row.polish_title,
            release_date=item.release_date,
            release_precision=item.release_precision,
            release_year=release_year(item),
            unreleased=row.unreleased,
            length=item.length,
            priority=item.priority,
            pin_position=item.pin_position,
            owned=item.owned,
            want_lines=[WantBriefOut(platform=w.platform, format=w.format) for w in row.want_lines],
            tags=list(row.tags),
            creators=list(row.creators),
            parts=row.parts,
            sections=row.sections,
            session_id=row.session_id,
            rated_session_id=row.rated_session_id,
            progress=row.progress,
            status=item.status,
            quality=stars(item.quality),
            enjoyment=stars(item.enjoyment),
            unsplit=row.unsplit,
            finish_date=item.finish_date,
            platform=row.platform,
            all_time=item.all_time,
            period_favourite=item.period_favourite,
            note_excerpt=row.note_excerpt,
            hidden_from_friends=row.hidden_from_friends,
            cover=CoverUrlsOut(
                thumb=row.cover.thumb, tile=row.cover.tile, generated=row.cover.generated
            ),
            breakdown=BreakdownOut(
                est_hours=breakdown.est_hours,
                length_estimated=breakdown.length_estimated,
                priority=breakdown.priority,
                priority_estimated=breakdown.priority_estimated,
                owned=breakdown.owned,
                length_term=breakdown.length_term,
                priority_term=breakdown.priority_term,
                owned_term=breakdown.owned_term,
                total=breakdown.total,
            ),
        )

    groups = [
        GroupOut(
            key=group.key,
            label=group.label,
            count=len(group.items),
            items=[item_out(item) for item in group.items],
        )
        for group in library.groups
    ]
    return LibraryOut(
        medium=medium,
        policy_id=library.policy_id,
        policy_name=library.policy_name,
        total=sum(group.count for group in groups),
        groups=groups,
    )


@router.get("/periods")
def list_periods(db: Db) -> list[PeriodOut]:
    """Every PERIOD: undated ones first, then by start date."""
    return [
        PeriodOut(id=p.id, name=p.name, kind=p.kind, start_date=p.start_date, end_date=p.end_date)
        for p in service.list_periods(db)
    ]


@router.get("/settings")
def get_settings(db: Db) -> Preferences:
    """The user settings, with every MEDIUM's HALL OF FAME caps filled in."""
    return with_all_caps(load_preferences(db))


@router.put("/settings")
def put_settings(body: Preferences, db: Db) -> Preferences:
    """Replace the user settings (title shown first, HALL OF FAME caps per MEDIUM)."""
    return with_all_caps(save_preferences(db, body))
