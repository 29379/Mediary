"""ENTRY, SESSION, COPY, WANT line and PIN routes (thin; logic in mediary.library.service).

Every change returns the whole entry as the entry page shows it.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from mediary.api.covers import CoverOut
from mediary.api.deps import Db, Jobs
from mediary.api.hall_of_fame import OverCapPeriodOut, over_cap_periods
from mediary.api.imports import JobStarted
from mediary.covers import service as covers
from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.imports import refresh
from mediary.jobs import JobContext
from mediary.library import deletions, locks, protection, service, wanted
from mediary.library.enums import CopyFormat, DatePrecision, Medium, PlatformKind, Status
from mediary.library.listing import build_item, cover_urls, creators, parts
from mediary.library.media import load_media_settings
from mediary.library.merge import MergeError, merge_entries
from mediary.library.models import Copy, Entry, EntrySession, WantLine
from mediary.library.quick_add import run_complete_entry
from mediary.library.rules import latest_session, rating_to_stars, representative_ratings
from mediary.preferences.service import display_title, load_preferences

router = APIRouter(prefix="/api/entries", tags=["entries"])
session_router = APIRouter(prefix="/api/sessions", tags=["entries"])
copy_router = APIRouter(prefix="/api/copies", tags=["entries"])
want_line_router = APIRouter(prefix="/api/want-lines", tags=["entries"])
pin_router = APIRouter(prefix="/api/pins", tags=["entries"])

Stars = Annotated[float, Field(ge=0.5, le=5, multiple_of=0.5)]
Priority = Annotated[int, Field(ge=1, le=10)]

# --- Output ----------------------------------------------------------------------------------


class ExternalIdOut(BaseModel):
    source: str
    value: str
    url: str | None


class WorkOut(BaseModel):
    id: uuid.UUID
    medium: Medium
    title: str  # by the title-language preference
    original_title: str
    polish_title: str | None
    release_date: date | None
    release_precision: DatePrecision
    length: float | None
    length_unit: str
    # What SESSION PROGRESS counts (TV: episodes; else the LENGTH unit), and out of how many
    # (the WORK's parts, e.g. episodes) when it counts parts.
    progress_unit: str
    progress_total: int | None
    details: dict[str, Any]  # without the lock bookkeeping
    # The makers' names, kept in `details[creator_detail]` (media.toml: artists, authors,
    # directors...); `creator_detail` is null for a MEDIUM without such a field.
    creators: list[str]
    creator_detail: str | None
    external_ids: list[ExternalIdOut]
    # Locked fields (edited by hand; `original_title`, `polish_title`, `release_date`,
    # `length`, `creators`, `ids:<source>`) → the fetched value "Revert to fetched" restores
    # (a release date as `{date, precision}`; null for an ID).
    locks: dict[str, Any]


class ImportedScoreOut(BaseModel):
    source: str
    value: float
    scale_min: float
    scale_max: float
    rated_on: date | None


class SessionOut(BaseModel):
    id: uuid.UUID
    sequence: int
    status: Status
    start_date: date | None
    start_precision: DatePrecision
    finish_date: date | None
    finish_precision: DatePrecision
    period_id: uuid.UUID | None
    period_name: str | None
    quality: float | None  # stars, 0.5-5
    enjoyment: float | None
    unsplit: bool
    progress: float | None
    note: str | None
    platform_id: uuid.UUID | None
    platform_name: str | None
    imported_scores: list[ImportedScoreOut]
    favourite_in: list[uuid.UUID]  # PERIODS whose favourites (❤️) hold this session


class CopyOut(BaseModel):
    id: uuid.UUID
    platform_id: uuid.UUID
    platform_name: str
    format: CopyFormat


class WantLineOut(BaseModel):
    """A WANT line (stage 31): the ENTRY is wanted on this PLATFORM, in the format it implies
    (None on "Either": any platform, any format)."""

    id: uuid.UUID
    platform_id: uuid.UUID
    platform_name: str
    platform_kind: PlatformKind
    format: CopyFormat | None
    drm_free: bool


class HofFavouriteOut(BaseModel):
    period_id: uuid.UUID
    period_name: str
    session_id: uuid.UUID


class HofStateOut(BaseModel):
    all_time: bool
    all_time_position: int | None
    period_favourites: list[HofFavouriteOut]


class CoverUrlsOut(BaseModel):
    thumb: str
    tile: str
    generated: bool  # a TITLE TILE: no cover yet


class EntryOut(BaseModel):
    id: uuid.UUID
    work: WorkOut
    priority: int | None
    pin_position: int | None
    hidden_from_friends: bool  # VISIBILITY (stage 40): left out of the FRIENDS FILE
    # PROTECTED (stage 48): the ENTRY's own switch (null = its MEDIUM's default) and the result
    protected: bool | None
    protected_effective: bool
    want_lines: list[WantLineOut]  # WANT; empty = not wanted
    tags: list[str]
    custom_fields: dict[str, Any]
    status: Status
    quality: float | None  # the representative (latest rated) session's, in stars
    enjoyment: float | None
    unsplit: bool
    sessions: list[SessionOut]  # newest first
    copies: list[CopyOut]
    hof: HofStateOut
    cover: CoverUrlsOut
    covers: list[CoverOut]  # history, newest first


class DuplicateOut(BaseModel):
    message: str
    entry_id: uuid.UUID | None  # the entry that has the external ID or the same title
    by_title: bool = False  # only the title (+ year) matched: resend with `force` to add anyway


class DuplicateResponse(BaseModel):
    detail: DuplicateOut


def stars(rating: int | None) -> float | None:
    return None if rating is None else rating_to_stars(rating)


def _session_out(session: EntrySession, favourites: list[PeriodFavourite]) -> SessionOut:
    return SessionOut(
        id=session.id,
        sequence=session.sequence,
        status=session.status,
        start_date=session.start_date,
        start_precision=session.start_precision,
        finish_date=session.finish_date,
        finish_precision=session.finish_precision,
        period_id=session.period_id,
        period_name=session.period.name if session.period else None,
        quality=stars(session.quality),
        enjoyment=stars(session.enjoyment),
        unsplit=session.unsplit,
        progress=session.progress,
        note=session.note,
        platform_id=session.platform_id,
        platform_name=session.platform.name if session.platform else None,
        imported_scores=[
            ImportedScoreOut(
                source=score.source,
                value=score.value,
                scale_min=score.scale_min,
                scale_max=score.scale_max,
                rated_on=score.rated_on,
            )
            for score in session.imported_scores
        ],
        favourite_in=[fav.period_id for fav in favourites if fav.session_id == session.id],
    )


def entry_out(db: Session, entry_id: uuid.UUID) -> EntryOut:
    """The entry as stored now (pending changes flushed, stale objects reloaded)."""
    db.flush()
    db.expire_all()
    try:
        entry = service.load_entry(db, entry_id)
    except service.NotFoundError as error:
        raise HTTPException(404, str(error)) from error
    preferences = load_preferences(db)
    work = entry.work
    session_ids = [session.id for session in entry.sessions]
    all_time = db.scalar(select(AllTimeItem).where(AllTimeItem.entry_id == entry.id))
    favourites = list(
        db.scalars(select(PeriodFavourite).where(PeriodFavourite.session_id.in_(session_ids)))
    )
    history = covers.entry_covers(db, entry.id)
    current = next((c for c in history if c.current and not c.rejected), None)
    item = build_item(
        entry, preferences, all_time=all_time is not None, period_favourite=bool(favourites)
    )
    urls = cover_urls(item, current.derivative_key if current else None)
    ratings = representative_ratings(entry)
    medium = load_media_settings()[work.medium]
    return EntryOut(
        id=entry.id,
        work=WorkOut(
            id=work.id,
            medium=work.medium,
            title=display_title(work.original_title, work.polish_title, preferences),
            original_title=work.original_title,
            polish_title=work.polish_title,
            release_date=work.release_date,
            release_precision=work.release_precision,
            length=work.length,
            length_unit=medium.length_unit,
            progress_unit=medium.progress_unit or medium.length_unit,
            progress_total=parts(work) if medium.progress_unit else None,
            details=locks.public_details(work.details),
            creators=list(creators(work)),
            creator_detail=medium.creator_detail,
            locks=locks.locks(work),
            external_ids=[
                ExternalIdOut(
                    source=i.source, value=i.value, url=service.external_link(i.source, i.value)
                )
                for i in sorted(work.external_ids, key=lambda i: i.source)
            ],
        ),
        priority=entry.priority,
        pin_position=entry.pin_position,
        hidden_from_friends=entry.hidden_from_friends,
        protected=entry.protected,
        protected_effective=protection.is_protected(entry, protection.load_defaults(db)),
        want_lines=[
            WantLineOut(
                id=line.id,
                platform_id=line.platform_id,
                platform_name=line.platform.name,
                platform_kind=line.platform.kind,
                format=line.format,
                drm_free=line.platform.drm_free,
            )
            for line in sorted(entry.want_lines, key=lambda w: w.platform.name.casefold())
        ],
        tags=sorted(tag.name for tag in entry.tags),
        custom_fields=entry.custom_fields,
        status=latest_session(entry.sessions).status,
        quality=stars(ratings.quality) if ratings else None,
        enjoyment=stars(ratings.enjoyment) if ratings else None,
        unsplit=ratings.session.unsplit if ratings else False,
        sessions=[
            _session_out(session, favourites)
            for session in sorted(entry.sessions, key=lambda s: s.sequence, reverse=True)
        ],
        copies=[
            CopyOut(
                id=c.id, platform_id=c.platform_id, platform_name=c.platform.name, format=c.format
            )
            for c in entry.copies
        ],
        hof=HofStateOut(
            all_time=all_time is not None,
            all_time_position=all_time.position if all_time else None,
            period_favourites=[
                HofFavouriteOut(
                    period_id=f.period_id, period_name=f.period.name, session_id=f.session_id
                )
                for f in favourites
            ],
        ),
        cover=CoverUrlsOut(thumb=urls.thumb, tile=urls.tile, generated=urls.generated),
        covers=[CoverOut.of(cover) for cover in history],
    )


# --- Input -----------------------------------------------------------------------------------


class EntryCreate(BaseModel):
    """A new entry, typed by hand or from a SOURCE candidate (pass its `external_ids`)."""

    medium: Medium
    title: str = Field(min_length=1)
    polish_title: str | None = None
    release_date: date | None = None
    release_precision: DatePrecision | None = None  # default: day when a date is given
    length: float | None = Field(default=None, ge=0)
    external_ids: dict[str, str] = {}
    details: dict[str, Any] = {}
    priority: Priority | None = None
    force: bool = False  # add even though an entry with the same title (+ year) exists


class EntryPatch(BaseModel):
    """Only the fields sent change. `priority: null` clears the PRIORITY."""

    priority: Priority | None = None
    tags: list[str] | None = None
    hidden_from_friends: bool | None = None  # "Hide from friends" (stage 40)
    # PROTECTED (stage 48): true / false, or null to follow the MEDIUM's default.
    protected: bool | None = None


class SessionIn(BaseModel):
    """Only the fields sent change. Dates take a precision (day when left out); a date of
    null clears it. Editing a rating or `confirm_split` clears UNSPLIT. A dated session's PERIOD
    follows its dates; `period_id` sets it by hand only while the session has no date (422
    otherwise)."""

    status: Status | None = None
    start_date: date | None = None
    start_precision: DatePrecision | None = None
    finish_date: date | None = None
    finish_precision: DatePrecision | None = None
    period_id: uuid.UUID | None = None
    quality: Stars | None = None
    enjoyment: Stars | None = None
    progress: float | None = Field(default=None, ge=0)
    note: str | None = None
    platform_id: uuid.UUID | None = None
    confirm_split: bool = False


class CopyIn(BaseModel):
    """A COPY on a PLATFORM; the PLATFORM implies physical or digital."""

    platform_id: uuid.UUID


class CopyPatch(BaseModel):
    platform_id: uuid.UUID | None = None


class PinOrderIn(BaseModel):
    entry_ids: list[uuid.UUID] = Field(min_length=1)


class PinOut(BaseModel):
    entry_id: uuid.UUID
    pin_position: int


# Fields that cannot be null: a null for them means "leave as is".
_NOT_NULL = {
    "hidden_from_friends",
    "status",
    "start_precision",
    "finish_precision",
    "confirm_split",
    "tags",
}


def changes_of(body: BaseModel) -> dict[str, Any]:
    return {
        key: value
        for key, value in body.model_dump(exclude_unset=True).items()
        if not (key in _NOT_NULL and value is None)
    }


def _entry(db: Session, entry_id: uuid.UUID) -> Entry:
    try:
        return service.load_entry(db, entry_id)
    except service.NotFoundError as error:
        raise HTTPException(404, str(error)) from error


def _session(db: Session, session_id: uuid.UUID) -> EntrySession:
    try:
        return service.get_session(db, session_id)
    except service.NotFoundError as error:
        raise HTTPException(404, str(error)) from error


@contextmanager
def _invalid_input() -> Iterator[None]:
    """Bad references and values in a change are the client's error (422)."""
    try:
        yield
    except (service.NotFoundError, ValueError) as error:
        raise HTTPException(422, str(error)) from error


# --- Entries ---------------------------------------------------------------------------------


def new_work(body: EntryCreate) -> service.NewWork:
    precision = body.release_precision or (
        DatePrecision.DAY if body.release_date else DatePrecision.UNKNOWN
    )
    return service.NewWork(
        medium=body.medium,
        title=body.title.strip(),
        polish_title=body.polish_title or None,
        release_date=body.release_date,
        release_precision=precision,
        length=body.length,
        external_ids=body.external_ids,
        details=body.details,
        priority=body.priority,
        allow_same_title=body.force,
    )


@contextmanager
def duplicate_as_409() -> Iterator[None]:
    """A taken external ID or the same title (+ year) → 409 with the ENTRY that has it."""
    try:
        yield
    except service.DuplicateWorkError as error:
        detail = DuplicateOut(message=str(error), entry_id=error.entry_id, by_title=error.by_title)
        raise HTTPException(409, detail.model_dump(mode="json")) from error


@router.post("", status_code=201, responses={409: {"model": DuplicateResponse}})
def create_entry(body: EntryCreate, db: Db) -> EntryOut:
    """A new WORK + ENTRY with one Backlog session. 409 when an external ID is taken."""
    with duplicate_as_409():
        entry = service.create_entry(db, new_work(body))
    return entry_out(db, entry.id)


@router.get("/{entry_id}")
def get_entry(entry_id: uuid.UUID, db: Db, request: Request, jobs: Jobs) -> EntryOut:
    """The entry page. Data from a SOURCE past its keep-by age (TMDB: 6 months) is refreshed
    in a background job, at most once per WORK while the server runs (design tree A5)."""
    out = entry_out(db, entry_id)
    work = out.work
    ids = {external.source for external in work.external_ids}
    # A PROTECTED entry (stage 48) is never refreshed; its data stays as the owner keeps it.
    stale = (
        [] if out.protected_effective else refresh.stale_sources(ids, work.details, date.today())
    )
    claimed: set[uuid.UUID] = request.app.state.refresh_claims
    if stale and work.id not in claimed:
        claimed.add(work.id)
        sessions, settings = request.app.state.sessions, request.app.state.settings

        def run(_: JobContext) -> dict[str, Any]:
            return refresh.run_refresh(sessions, settings, work.id, stale)

        jobs.submit("refresh", run)
    return out


@router.patch("/{entry_id}")
def update_entry(entry_id: uuid.UUID, body: EntryPatch, db: Db) -> EntryOut:
    service.update_entry(db, _entry(db, entry_id), changes_of(body))
    return entry_out(db, entry_id)


def _session_periods(entry: Entry) -> set[uuid.UUID]:
    """The PERIODS the ENTRY's SESSIONS are in: where its loss can shrink a ❤️ cap."""
    return {session.period_id for session in entry.sessions if session.period_id is not None}


class DeleteEntryOut(BaseModel):
    # Stage 51 (ADR-0027): the PERIODS whose ❤️ list the delete left over its cap (their cap
    # shrank); the entry page offers a trim before it leaves.
    over_cap_periods: list[OverCapPeriodOut] = []


@router.delete("/{entry_id}")
def delete_entry(entry_id: uuid.UUID, db: Db) -> DeleteEntryOut:
    """The owner's delete. It is recorded as a DELETED ENTRY first (stage 48), so no importer
    brings it back until it is restored. Answers the ❤️ lists left over their cap."""
    entry = _entry(db, entry_id)
    medium, periods = entry.work.medium, _session_periods(entry)
    deletions.record_deletion(db, entry)
    service.delete_entry(db, entry)
    return DeleteEntryOut(over_cap_periods=over_cap_periods(db, medium, periods))


class MergeIn(BaseModel):
    target_entry_id: uuid.UUID  # the entry that is kept


class MergeOut(BaseModel):
    entry: EntryOut  # the kept entry, after the merge
    moved: dict[str, int]  # what moved, e.g. {"sessions": 2, "copies": 1}
    kept: list[str]  # the kept entry's own values that won, e.g. "steam ID 292030"
    # Stage 51: ❤️ lists the merge left over their cap (two entries' sessions became one's).
    over_cap_periods: list[OverCapPeriodOut] = []


@router.post("/{entry_id}/merge", responses={422: {"description": "not mergeable"}})
def merge_entry(entry_id: uuid.UUID, body: MergeIn, db: Db) -> MergeOut:
    """Merge this ENTRY (a duplicate) into `target_entry_id` and delete it with its WORK (K.10).
    Sessions, copies, IDs, covers, 🏆, tier-list tiles and side-dataset links move over."""
    source, target = _entry(db, entry_id), _entry(db, body.target_entry_id)
    medium, periods = target.work.medium, _session_periods(source) | _session_periods(target)
    try:
        report = merge_entries(db, source, target)
    except MergeError as error:
        raise HTTPException(422, str(error)) from error
    over = over_cap_periods(db, medium, periods)
    return MergeOut(
        entry=entry_out(db, target.id), moved=report.moved, kept=report.kept, over_cap_periods=over
    )


@router.post(
    "/{entry_id}/enrich",
    status_code=202,
    responses={409: {"description": "the entry is protected"}},
)
def enrich_entry(entry_id: uuid.UUID, db: Db, request: Request, jobs: Jobs) -> JobStarted:
    """Enrich / refresh (stage 29): a job asks every SOURCE of the WORK's MEDIUM again,
    replaces the details they give and fills empty fields (locked fields stay as edited),
    then fetches a cover if there is none. Unsure matches go to IMPORT REVIEW. A PROTECTED
    entry is refused (409, stage 48): unprotect it first."""
    entry = _entry(db, entry_id)
    if protection.is_protected(entry, protection.load_defaults(db)):
        raise HTTPException(409, "this entry is protected; unprotect it to enrich it")
    work_id = entry.work_id
    sessions, settings = request.app.state.sessions, request.app.state.settings

    def run(context: JobContext) -> dict[str, Any]:
        return run_complete_entry(
            sessions, settings, work_id, entry_id, context.report, manual=True
        )

    return JobStarted(job_id=jobs.submit("enrich", run))


# --- Sessions --------------------------------------------------------------------------------


@router.post("/{entry_id}/sessions", status_code=201)
def add_session(entry_id: uuid.UUID, db: Db, body: SessionIn | None = None) -> EntryOut:
    """Add a session after the latest one: with no body, a Backlog session (queue a replay)."""
    entry = _entry(db, entry_id)
    with _invalid_input():
        service.add_session(db, entry, changes_of(body) if body is not None else {})
    return entry_out(db, entry_id)


class SessionUpdateOut(EntryOut):
    # Stage 49 (ADR-0025): the old / new PERIOD of a moved session when its ❤️ list is now over
    # its cap (a ❤️ moved in, or the cap shrank); the entry page offers a trim at once.
    over_cap_periods: list[OverCapPeriodOut] = []


@session_router.patch("/{session_id}")
def update_session(session_id: uuid.UUID, body: SessionIn, db: Db) -> SessionUpdateOut:
    """Edit a session. A PERIOD change takes its ❤️ along for a 🏆 entry, else removes it."""
    session = _session(db, session_id)
    medium = session.entry.work.medium
    old_period_id = session.period_id
    with _invalid_input():
        service.update_session(db, session, changes_of(body))
    new_period_id = session.period_id
    moved = [] if new_period_id == old_period_id else [old_period_id, new_period_id]
    over = over_cap_periods(db, medium, [p for p in moved if p is not None])
    out = entry_out(db, session.entry_id)
    return SessionUpdateOut.model_validate({**out.model_dump(), "over_cap_periods": over})


@session_router.delete("/{session_id}", responses={409: {"description": "the last session"}})
def delete_session(session_id: uuid.UUID, db: Db) -> SessionUpdateOut:
    """Delete a session; an entry's last session cannot be deleted (409). Answers the ❤️ list
    of its PERIOD when the loss left it over its cap (stage 51)."""
    session = _session(db, session_id)
    entry_id, medium, period_id = session.entry_id, session.entry.work.medium, session.period_id
    try:
        service.delete_session(db, session)
    except service.LastSessionError as error:
        raise HTTPException(409, str(error)) from error
    over = over_cap_periods(db, medium, [] if period_id is None else [period_id])
    out = entry_out(db, entry_id)
    return SessionUpdateOut.model_validate({**out.model_dump(), "over_cap_periods": over})


# --- Copies ----------------------------------------------------------------------------------


@router.post("/{entry_id}/copies", status_code=201)
def add_copy(entry_id: uuid.UUID, body: CopyIn, db: Db) -> EntryOut:
    entry = _entry(db, entry_id)
    with _invalid_input():
        service.add_copy(db, entry, body.platform_id)
    return entry_out(db, entry_id)


def _copy_entry(db: Session, copy_id: uuid.UUID) -> tuple[Copy, uuid.UUID]:
    try:
        copy = service.get_copy(db, copy_id)
    except service.NotFoundError as error:
        raise HTTPException(404, str(error)) from error
    return copy, copy.entry_id


@copy_router.patch("/{copy_id}")
def update_copy(copy_id: uuid.UUID, body: CopyPatch, db: Db) -> EntryOut:
    copy, entry_id = _copy_entry(db, copy_id)
    with _invalid_input():
        service.update_copy(db, copy, body.platform_id)
    return entry_out(db, entry_id)


@copy_router.delete("/{copy_id}")
def delete_copy(copy_id: uuid.UUID, db: Db) -> EntryOut:
    copy, entry_id = _copy_entry(db, copy_id)
    service.delete_copy(db, copy)
    return entry_out(db, entry_id)


# --- WANT lines (stage 31) -------------------------------------------------------------------


class WantLineIn(BaseModel):
    """A want line on a PLATFORM (its implied format) or on "Either" (kind any)."""

    platform_id: uuid.UUID


class WantLinePatch(BaseModel):
    platform_id: uuid.UUID | None = None


@contextmanager
def _want_line_errors() -> Iterator[None]:
    """A line the ENTRY already has → 409; a bad PLATFORM → 422."""
    try:
        yield
    except wanted.WantLineExistsError as error:
        raise HTTPException(409, str(error)) from error
    except (service.NotFoundError, ValueError) as error:
        raise HTTPException(422, str(error)) from error


@router.post(
    "/{entry_id}/want-lines", status_code=201, responses={409: {"description": "already wanted"}}
)
def add_want_line(entry_id: uuid.UUID, body: WantLineIn, db: Db) -> EntryOut:
    entry = _entry(db, entry_id)
    with _want_line_errors():
        wanted.add_want_line(db, entry, body.platform_id)
    return entry_out(db, entry_id)


def _want_line(db: Session, line_id: uuid.UUID) -> WantLine:
    try:
        return wanted.get_want_line(db, line_id)
    except service.NotFoundError as error:
        raise HTTPException(404, str(error)) from error


@want_line_router.patch("/{line_id}", responses={409: {"description": "already wanted"}})
def update_want_line(line_id: uuid.UUID, body: WantLinePatch, db: Db) -> EntryOut:
    line = _want_line(db, line_id)
    entry_id = line.entry_id
    with _want_line_errors():
        wanted.update_want_line(db, line, body.platform_id)
    return entry_out(db, entry_id)


@want_line_router.delete("/{line_id}")
def delete_want_line(line_id: uuid.UUID, db: Db) -> EntryOut:
    line = _want_line(db, line_id)
    entry_id = line.entry_id
    wanted.delete_want_line(db, line)
    return entry_out(db, entry_id)


# --- Pins ------------------------------------------------------------------------------------


@router.put("/{entry_id}/pin")
def pin_entry(entry_id: uuid.UUID, db: Db) -> EntryOut:
    """PIN the entry: it leads its group, after the entries pinned before it."""
    service.pin(db, _entry(db, entry_id))
    return entry_out(db, entry_id)


@router.delete("/{entry_id}/pin")
def unpin_entry(entry_id: uuid.UUID, db: Db) -> EntryOut:
    service.unpin(db, _entry(db, entry_id))
    return entry_out(db, entry_id)


@pin_router.put("/order")
def reorder_pins(body: PinOrderIn, db: Db) -> list[PinOut]:
    """Pin the given entries in this order (a group's pinned rows after a drag)."""
    try:
        entries = service.reorder_pins(db, body.entry_ids)
    except service.NotFoundError as error:
        raise HTTPException(404, str(error)) from error
    return [PinOut(entry_id=e.id, pin_position=e.pin_position or 0) for e in entries]
