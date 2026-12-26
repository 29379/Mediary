"""FRIENDS (stages 40-42): the FRIENDS FILE export (thin; logic in mediary.friends)."""

import uuid
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from mediary.api.dashboards import QualityShare, WidgetBase, WidgetOut, _scope, _widget
from mediary.api.deps import Db, Jobs
from mediary.api.entries import duplicate_as_409, stars
from mediary.api.imports import JobStarted, _import_path
from mediary.config import Settings
from mediary.dashboards.queries import PeriodMode
from mediary.dashboards.saved import WidgetKind
from mediary.dashboards.settings import load_dashboard_settings
from mediary.export import StoredFile
from mediary.friends import service
from mediary.friends.compare import Disagreement, FriendWorkView, Side, compare, friend_views
from mediary.friends.export import find_friends_file, list_friends_files, write_friends_file
from mediary.friends.facts import load_friend_facts
from mediary.friends.library import friend_library
from mediary.friends.models import Friend, FriendPeriodRow, FriendWorkRow
from mediary.friends.settings import load_friends_settings
from mediary.jobs import JobContext
from mediary.library import quick_add as quick_add_logic
from mediary.library.enums import CopyFormat, Medium, Status
from mediary.library.service import NewWork

router = APIRouter(prefix="/api/friends", tags=["friends"])


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


class FriendsExportOut(BaseModel):
    file: StoredFile
    path: str  # where the file is on the PC running the server
    counts: dict[str, int]  # rows per section: works, entries, sessions, ..., tombstones


@router.post("/export")
def export_for_friends(request: Request, db: Db) -> FriendsExportOut:
    """Write a FRIENDS FILE (`data/exports/mediary-friends-<time>.mediary.json.gz`): the
    fixed VISIBILITY rules, Hidden entries as TOMBSTONES, never a note (ADR-0013)."""
    settings = _settings(request)
    made = write_friends_file(db, settings.data_dir, settings.exports.keep)
    db.commit()
    return FriendsExportOut(file=made.file, path=str(made.path), counts=made.counts)


@router.get("/exports")
def get_friends_exports(request: Request) -> list[StoredFile]:
    """FRIENDS FILES in data/exports/, newest first."""
    return list_friends_files(_settings(request).data_dir)


@router.get("/exports/{name}", response_class=FileResponse)
def download_friends_export(request: Request, name: str) -> FileResponse:
    path = find_friends_file(_settings(request).data_dir, name)
    if path is None:
        raise HTTPException(404, "no such file")
    return FileResponse(path, media_type="application/gzip", filename=path.name)


# --- Friends (stage 41) ----------------------------------------------------------------------


class FriendOut(BaseModel):
    id: uuid.UUID
    name: str
    install_id: uuid.UUID
    last_import_at: datetime | None
    last_exported_at: datetime | None  # when the newest imported file was made
    entries: dict[Medium, int]  # per MEDIUM


class FriendImport(BaseModel):
    path: str = Field(min_length=1)  # a .mediary.json.gz under one of `[imports] roots`
    name: str | None = Field(default=None, max_length=60)  # default: the file name


@router.get("")
def get_friends(db: Db) -> list[FriendOut]:
    return [
        FriendOut(
            id=s.friend.id,
            name=s.friend.name,
            install_id=s.friend.install_id,
            last_import_at=s.friend.last_import_at,
            last_exported_at=s.friend.last_exported_at,
            entries=s.entries,
        )
        for s in service.list_friends(db)
    ]


@router.post("/import", status_code=status.HTTP_202_ACCEPTED)
def import_friend(body: FriendImport, request: Request, jobs: Jobs) -> JobStarted:
    """Import a friend's FRIENDS FILE by its path on this PC (a job). Hostile input: a bad file
    fails the job with the reason and changes nothing. Re-importing a newer file of the same
    friend (install UUID) updates them; TOMBSTONES delete their rows."""
    path = _import_path(body.path, request)
    sessions = request.app.state.sessions
    settings = request.app.state.settings

    def run(context: JobContext) -> dict[str, Any]:
        return service.run_friend_import(sessions, settings, path, body.name, context)

    return JobStarted(job_id=jobs.submit("import:friend", run))


@router.delete("/{friend_id}", status_code=204, responses={404: {"description": "not found"}})
def delete_friend(friend_id: uuid.UUID, request: Request, db: Db) -> Response:
    """Remove a friend: all their rows, and the cover files only they used."""
    try:
        friend = service.get_friend(db, friend_id)
    except service.FriendNotFoundError as error:
        raise HTTPException(404, str(error)) from error
    service.delete_friend(db, _settings(request).data_dir, friend)
    db.commit()
    return Response(status_code=204)


# --- Friend pages and comparison (stage 42) ------------------------------------------------


def _friend(db: Db, friend_id: uuid.UUID) -> Friend:
    try:
        return service.get_friend(db, friend_id)
    except service.FriendNotFoundError as error:
        raise HTTPException(404, str(error)) from error


class SideOut(BaseModel):
    quality: float | None  # stars
    enjoyment: float | None
    favourite: bool


class FriendWorkOut(BaseModel):
    friend_work_id: uuid.UUID
    title: str
    release_year: int | None
    thumb: str
    generated: bool  # a TITLE TILE
    my_entry_id: uuid.UUID | None  # set: the WORK is in my library
    theirs: SideOut
    mine: SideOut | None


def _side(side: Side) -> SideOut:
    return SideOut(
        quality=stars(side.ratings.quality),
        enjoyment=stars(side.ratings.enjoyment),
        favourite=side.favourite,
    )


def _view(view: FriendWorkView) -> FriendWorkOut:
    return FriendWorkOut(
        friend_work_id=view.friend_work_id,
        title=view.title,
        release_year=view.release_year,
        thumb=view.thumb,
        generated=view.generated,
        my_entry_id=view.my_entry_id,
        theirs=_side(view.theirs),
        mine=_side(view.mine) if view.mine else None,
    )


class OwnedOut(BaseModel):
    platform: str
    format: CopyFormat | None


class FriendLibraryItemOut(FriendWorkOut):
    status: Status
    priority: int | None
    copies: list[OwnedOut]
    want_lines: list[OwnedOut]
    all_time: bool
    period_favourite: bool
    sessions: int


class FriendLibraryOut(BaseModel):
    friend_id: uuid.UUID
    friend_name: str
    medium: Medium
    items: list[FriendLibraryItemOut]


@router.get("/{friend_id}/library", responses={404: {"description": "not found"}})
def get_friend_library(
    friend_id: uuid.UUID, db: Db, medium: Medium = Medium.GAME
) -> FriendLibraryOut:
    """A friend's library of one MEDIUM, read-only: by STATUS, then title."""
    friend = _friend(db, friend_id)
    rows = friend_library(db, friend.id, medium)
    db.commit()  # the refreshed links to my WORKS
    return FriendLibraryOut(
        friend_id=friend.id,
        friend_name=friend.name,
        medium=medium,
        items=[
            FriendLibraryItemOut(
                **_view(r.view).model_dump(),
                status=r.status,
                priority=r.priority,
                copies=[OwnedOut(platform=o.platform, format=o.format) for o in r.copies],
                want_lines=[OwnedOut(platform=o.platform, format=o.format) for o in r.want_lines],
                all_time=r.all_time,
                period_favourite=r.period_favourite,
                sessions=r.sessions,
            )
            for r in rows
        ],
    )


class FriendPeriodOut(BaseModel):
    id: uuid.UUID
    name: str
    start_date: date | None
    end_date: date | None


@router.get("/{friend_id}/periods", responses={404: {"description": "not found"}})
def get_friend_periods(friend_id: uuid.UUID, db: Db) -> list[FriendPeriodOut]:
    _friend(db, friend_id)
    rows = db.scalars(select(FriendPeriodRow).where(FriendPeriodRow.friend_id == friend_id))
    return [
        FriendPeriodOut(id=p.id, name=p.name, start_date=p.start_date, end_date=p.end_date)
        for p in rows
    ]


@router.get(
    "/{friend_id}/widgets/{kind}",
    responses={
        404: {"description": "unknown friend or period"},
        422: {"description": "bad period"},
    },
)
def get_friend_widget(
    friend_id: uuid.UUID,
    kind: WidgetKind,
    db: Db,
    medium: Medium = Medium.GAME,
    period_mode: PeriodMode = PeriodMode.PLAYED,
    period: str | None = None,
    quality_share: QualityShare = None,
) -> WidgetOut:
    """One preset widget over the friend's data (their PERIODS); same shapes as mine."""
    friend = _friend(db, friend_id)
    settings = load_dashboard_settings()
    facts = load_friend_facts(db, friend.id, medium)
    scope = _scope(facts, period_mode, period)
    base = WidgetBase(medium=medium, period_mode=period_mode, period=scope.label)
    share = settings.top_quality_share if quality_share is None else quality_share
    return _widget(kind, facts, scope, base, settings.top_n, share)


class DisagreementOut(BaseModel):
    work: FriendWorkOut
    difference: float  # theirs - mine, in stars


class ComparisonOut(BaseModel):
    friend_id: uuid.UUID
    friend_name: str
    medium: Medium
    shared: int
    shared_rated: dict[str, int]
    min_shared: int
    similarity: dict[str, float | None]  # Pearson per rating; null = not enough overlap
    disagreements: dict[str, list[DisagreementOut]]
    shared_favourites: list[FriendWorkOut]
    picks: list[FriendWorkOut]  # their played works I don't have, 🏆 / ❤️ first


def _disagreement(d: Disagreement) -> DisagreementOut:
    return DisagreementOut(work=_view(d.view), difference=d.difference / 2)


@router.get("/{friend_id}/compare", responses={404: {"description": "not found"}})
def compare_with_friend(
    friend_id: uuid.UUID, db: Db, medium: Medium = Medium.GAME
) -> ComparisonOut:
    """One friend vs me in one MEDIUM: biggest disagreements per rating, overlap and shared
    favourites, their picks I don't have, and the taste similarity (Pearson on WORKS both
    rated; below `min_shared_rated` it is null: "not enough overlap")."""
    friend = _friend(db, friend_id)
    sizes = load_friends_settings().comparison
    views = friend_views(db, friend.id, medium)
    db.commit()
    result = compare(
        views, medium, sizes.min_shared_rated, sizes.top_disagreements, sizes.max_picks
    )
    return ComparisonOut(
        friend_id=friend.id,
        friend_name=friend.name,
        medium=medium,
        shared=result.shared,
        shared_rated=result.shared_rated,
        min_shared=result.min_shared,
        similarity=result.similarity,
        disagreements={k: [_disagreement(d) for d in v] for k, v in result.disagreements.items()},
        shared_favourites=[_view(v) for v in result.shared_favourites],
        picks=[_view(v) for v in result.picks],
    )


class AddToBacklogIn(BaseModel):
    priority: int | None = Field(default=None, ge=1, le=10)


class AddToBacklogOut(BaseModel):
    entry_id: uuid.UUID
    job_id: uuid.UUID  # metadata + cover, as QUICK-ADD


@router.post(
    "/{friend_id}/works/{work_id}/add-to-backlog",
    status_code=201,
    responses={404: {"description": "not found"}, 409: {"description": "already in my library"}},
)
def add_to_my_backlog(
    friend_id: uuid.UUID,
    work_id: uuid.UUID,
    body: AddToBacklogIn,
    request: Request,
    jobs: Jobs,
) -> AddToBacklogOut:
    """Add a friend's WORK to my Backlog through the QUICK-ADD path (its validated external
    IDs; metadata and the cover come in a job). 409 with my ENTRY when I already have it."""
    sessions = request.app.state.sessions
    settings = request.app.state.settings
    with sessions.begin() as db:
        work = db.get(FriendWorkRow, work_id)
        if work is None or work.friend_id != friend_id:
            raise HTTPException(404, "work not found")
        new = NewWork(
            medium=work.medium,
            title=work.original_title,
            polish_title=work.polish_title,
            release_date=work.release_date,
            release_precision=work.release_precision,
            length=work.length,
            external_ids={str(k): str(v) for k, v in work.external_ids.items()},
            priority=body.priority,
        )
        with duplicate_as_409():
            entry = quick_add_logic.quick_add(db, new, None, date.today())
        entry_id, my_work_id = entry.id, entry.work_id
        work.local_work_id = my_work_id

    def run(context: JobContext) -> dict[str, Any]:
        return quick_add_logic.run_complete_entry(
            sessions, settings, my_work_id, entry_id, context.report, new=True
        )

    return AddToBacklogOut(entry_id=entry_id, job_id=jobs.submit("quick-add", run))
