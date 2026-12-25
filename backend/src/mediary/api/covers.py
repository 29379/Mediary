"""COVER routes (README §8). Downloads and image processing run as jobs (202 + job id)."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session, sessionmaker

from mediary.api.deps import Db, Jobs, read_image_body
from mediary.api.imports import JobStarted
from mediary.config import Settings
from mediary.covers import service
from mediary.covers.enums import CropMethod
from mediary.covers.models import Cover
from mediary.covers.pipeline import FetchStatus, open_pipeline
from mediary.covers.settings import load_cover_settings
from mediary.covers.storage import DERIVATIVE_KINDS, CoverStore, encode_webp
from mediary.covers.title_tile import render_title_tile
from mediary.jobs import JobContext
from mediary.library.enums import Medium
from mediary.library.media import load_media_settings

entry_router = APIRouter(prefix="/api/entries", tags=["covers"])
router = APIRouter(prefix="/api/covers", tags=["covers"])

_FILE_NAME = re.compile(r"^[0-9a-f]{64}\.webp$")
# Derivative and original files are named by content hash, so they never change.
_IMMUTABLE = {"Cache-Control": "public, max-age=31536000, immutable"}

BoxIn = Annotated[list[int], Field(min_length=4, max_length=4)]
Kind = Literal["full", "tile", "thumb"]


class CoverFiles(BaseModel):
    full: str
    tile: str
    thumb: str


class CoverOut(BaseModel):
    id: uuid.UUID
    entry_id: uuid.UUID
    source: str
    url: str | None
    fetched_at: datetime
    width: int
    height: int
    crop_box: list[int] | None
    method: CropMethod
    score: float | None
    rejected: bool
    current: bool
    to_check: bool
    files: CoverFiles | None
    original: str

    @classmethod
    def of(cls, cover: Cover) -> "CoverOut":
        key = cover.derivative_key
        files = (
            CoverFiles(**{kind: service.derivative_url(kind, key) for kind in DERIVATIVE_KINDS})
            if key
            else None
        )
        return cls(
            id=cover.id,
            entry_id=cover.entry_id,
            source=cover.source,
            url=cover.url,
            fetched_at=cover.fetched_at,
            width=cover.width,
            height=cover.height,
            crop_box=cover.crop_box,
            method=cover.method,
            score=cover.score,
            rejected=cover.rejected,
            current=cover.current,
            to_check=cover.to_check,
            files=files,
            original=service.original_url(cover.id),
        )


class CandidateOut(BaseModel):
    url: str
    source: str
    kind: str
    width: int | None
    height: int | None
    tried: bool
    rejected: bool


class CandidatesOut(BaseModel):
    candidates: list[CandidateOut]
    warnings: list[str]


class ChooseIn(BaseModel):
    """A candidate URL (downloaded if new) or an earlier cover of the entry."""

    url: str | None = None
    cover_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _one_of(self) -> "ChooseIn":
        if (self.url is None) == (self.cover_id is None):
            raise ValueError("give either url or cover_id")
        return self


class RecropIn(BaseModel):
    cover_id: uuid.UUID | None = None  # the current cover when omitted
    box: BoxIn | None = None  # [left, top, right, bottom] in original pixels; None = auto


class CoverRef(BaseModel):
    cover_id: uuid.UUID | None = None  # the current cover when omitted


class BulkRefetchIn(BaseModel):
    entry_ids: list[uuid.UUID] = Field(min_length=1)


class ToCheckOut(BaseModel):
    cover: CoverOut
    title: str
    year: int | None


def _sessions(request: Request) -> sessionmaker[Session]:
    sessions: sessionmaker[Session] = request.app.state.sessions
    return sessions


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def _store(request: Request) -> CoverStore:
    return CoverStore.for_data_dir(_settings(request).data_dir)


def _entry(db: Session, entry_id: uuid.UUID) -> None:
    try:
        service.load_entry(db, entry_id)
    except service.NotFoundError as error:
        raise HTTPException(404, str(error)) from error


def _covers(db: Session, entry_id: uuid.UUID) -> list[CoverOut]:
    return [CoverOut.of(cover) for cover in service.entry_covers(db, entry_id)]


@entry_router.post("/{entry_id}/cover/fetch", status_code=status.HTTP_202_ACCEPTED)
def fetch_cover(entry_id: uuid.UUID, request: Request, db: Db, jobs: Jobs) -> JobStarted:
    """Fetch a new cover: the first candidate not tried before. Its result says `fetched` or
    `exhausted` (nothing new; the cover is unchanged)."""
    _entry(db, entry_id)
    sessions, settings = _sessions(request), _settings(request)

    def run(_: JobContext) -> dict[str, Any]:
        with open_pipeline(sessions, settings) as pipeline:
            return pipeline.fetch(entry_id).as_dict()

    return JobStarted(job_id=jobs.submit("cover:fetch", run))


@entry_router.get("/{entry_id}/cover/candidates")
def cover_candidates(entry_id: uuid.UUID, request: Request, db: Db) -> CandidatesOut:
    """Every COVER CANDIDATE from the medium's sources ("choose another")."""
    _entry(db, entry_id)
    with open_pipeline(_sessions(request), _settings(request)) as pipeline:
        views, warnings = pipeline.candidates(entry_id)
    return CandidatesOut(
        candidates=[
            CandidateOut(
                url=view.candidate.url,
                source=view.candidate.source,
                kind=view.candidate.kind,
                width=view.candidate.width,
                height=view.candidate.height,
                tried=view.tried,
                rejected=view.rejected,
            )
            for view in views
        ],
        warnings=warnings,
    )


@entry_router.post("/{entry_id}/cover/choose", status_code=status.HTTP_202_ACCEPTED)
def choose_cover(
    entry_id: uuid.UUID, body: ChooseIn, request: Request, db: Db, jobs: Jobs
) -> JobStarted:
    """Make a candidate (by URL) or an earlier cover (by id) the current cover."""
    _entry(db, entry_id)
    sessions, settings = _sessions(request), _settings(request)
    url, cover_id = body.url, body.cover_id

    def run(_: JobContext) -> dict[str, Any]:
        if cover_id is not None:
            with sessions.begin() as job_db:
                return {"cover_id": str(service.choose(job_db, entry_id, cover_id).id)}
        with open_pipeline(sessions, settings) as pipeline:
            result = pipeline.fetch(entry_id, url)
        if result.cover_id is None:
            raise RuntimeError(result.message)
        return result.as_dict()

    return JobStarted(job_id=jobs.submit("cover:choose", run))


@entry_router.post(
    "/{entry_id}/cover/upload",
    status_code=status.HTTP_202_ACCEPTED,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"image/*": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def upload_cover(entry_id: uuid.UUID, request: Request, jobs: Jobs) -> JobStarted:
    """Upload or paste an image (the raw bytes as the request body). It is auto-cropped and
    becomes the current cover; re-crop it by hand afterwards if needed."""
    limit = load_cover_settings().pipeline.max_image_bytes
    data = await read_image_body(request, limit)
    if not data:
        raise HTTPException(422, f"send the image bytes as the body (at most {limit} bytes)")
    sessions, store = _sessions(request), _store(request)
    with sessions() as db:
        _entry(db, entry_id)

    def run(_: JobContext) -> dict[str, Any]:
        return {"cover_id": str(service.upload(sessions, store, entry_id, data))}

    return JobStarted(job_id=jobs.submit("cover:upload", run))


@entry_router.post("/{entry_id}/cover/recrop", status_code=status.HTTP_202_ACCEPTED)
def recrop_cover(
    entry_id: uuid.UUID, body: RecropIn, request: Request, db: Db, jobs: Jobs
) -> JobStarted:
    """Crop the stored original again: automatically, or by hand with a box."""
    _entry(db, entry_id)
    box = (body.box[0], body.box[1], body.box[2], body.box[3]) if body.box else None
    try:
        cover = service.find_cover(service.entry_covers(db, entry_id), body.cover_id)
        if box is not None:
            entry = service.load_entry(db, entry_id)
            pipeline = load_cover_settings().pipeline
            service.validate_box(
                cover,
                box,
                service.medium_settings(entry),
                pipeline.manual_ratio_tolerance,
                pipeline.manual_max_zoom_out,
            )
    except service.NotFoundError as error:
        raise HTTPException(404, str(error)) from error
    except service.InvalidCropError as error:
        raise HTTPException(422, str(error)) from error
    sessions, store, cover_id = _sessions(request), _store(request), cover.id

    def run(_: JobContext) -> dict[str, Any]:
        return {"cover_id": str(service.recrop_cover(sessions, store, entry_id, cover_id, box))}

    return JobStarted(job_id=jobs.submit("cover:recrop", run))


@entry_router.post("/{entry_id}/cover/reject")
def reject_cover(entry_id: uuid.UUID, body: CoverRef, db: Db) -> list[CoverOut]:
    """Reject a cover (the current one by default); re-fetches skip it. Returns every cover of
    the entry; the newest one not rejected becomes current."""
    _entry(db, entry_id)
    covers = service.entry_covers(db, entry_id)
    try:
        service.reject(covers, service.find_cover(covers, body.cover_id))
    except service.NotFoundError as error:
        raise HTTPException(404, str(error)) from error
    db.flush()
    return _covers(db, entry_id)


@entry_router.post("/{entry_id}/cover/clear")
def clear_cover(entry_id: uuid.UUID, db: Db) -> list[CoverOut]:
    """Use the TITLE TILE: no cover stays current, none is rejected. Returns every cover."""
    _entry(db, entry_id)
    service.clear_current(service.entry_covers(db, entry_id))
    db.flush()
    return _covers(db, entry_id)


@entry_router.post("/{entry_id}/cover/accept")
def accept_cover(entry_id: uuid.UUID, body: CoverRef, db: Db) -> CoverOut:
    """The crop is fine: the cover leaves COVERS TO CHECK."""
    _entry(db, entry_id)
    try:
        cover = service.find_cover(service.entry_covers(db, entry_id), body.cover_id)
    except service.NotFoundError as error:
        raise HTTPException(404, str(error)) from error
    service.accept(cover)
    db.flush()
    return CoverOut.of(cover)


@router.get("/to-check")
def covers_to_check(db: Db) -> list[ToCheckOut]:
    """COVERS TO CHECK: current covers whose auto-crop was unsure."""
    return [
        ToCheckOut(
            cover=CoverOut.of(cover),
            title=cover.entry.work.original_title,
            year=cover.entry.work.release_date.year if cover.entry.work.release_date else None,
        )
        for cover in service.covers_to_check(db)
    ]


@router.post("/bulk-refetch", status_code=status.HTTP_202_ACCEPTED)
def bulk_refetch(body: BulkRefetchIn, request: Request, jobs: Jobs) -> JobStarted:
    """Re-fetch covers for several entries in one job. The result lists each entry's outcome
    (`fetched`, `exhausted` with a message, or `failed`)."""
    sessions, settings, entry_ids = _sessions(request), _settings(request), body.entry_ids

    def run(context: JobContext) -> dict[str, Any]:
        with open_pipeline(sessions, settings) as pipeline:
            results = pipeline.bulk_refetch(entry_ids, context.report)
        counts = {s.value: sum(r.status is s for r in results) for s in FetchStatus}
        return {**counts, "entries": [result.as_dict() for result in results]}

    return JobStarted(job_id=jobs.submit("cover:bulk-refetch", run))


@router.get("/files/{kind}/{file_name}", response_class=FileResponse)
def cover_file(kind: Kind, file_name: str, request: Request) -> FileResponse:
    """A full / tile / thumb WebP derivative (URLs come with each cover)."""
    if not _FILE_NAME.match(file_name):
        raise HTTPException(404, "no such cover file")
    path = _store(request).derivative_path(kind, file_name.removesuffix(".webp"))
    if not path.is_file():
        raise HTTPException(404, "no such cover file")
    return FileResponse(path, media_type="image/webp", headers=_IMMUTABLE)


@router.get(
    "/title-tile", response_class=Response, responses={200: {"content": {"image/webp": {}}}}
)
def title_tile(
    title: Annotated[str, Query(min_length=1, max_length=300)],
    medium: Medium = Medium.GAME,
    kind: Kind = "thumb",
    year: int | None = None,
) -> Response:
    """The TITLE TILE shown where an entry has no cover, at the medium's `kind` size."""
    size = getattr(load_media_settings()[medium].cover_sizes, kind)
    quality = load_cover_settings().storage.webp_quality
    data = encode_webp(render_title_tile(title, year, size), quality)
    return Response(data, media_type="image/webp", headers=_IMMUTABLE)


@router.get("/{cover_id}/original", response_class=FileResponse)
def cover_original(cover_id: uuid.UUID, request: Request, db: Db) -> FileResponse:
    """The stored original, for cropping by hand."""
    cover = db.get(Cover, cover_id)
    if cover is None:
        raise HTTPException(404, "cover not found")
    path = _store(request).original_path(cover.original_file)
    if not path.is_file():
        raise HTTPException(404, "the original file is missing")
    return FileResponse(path, headers=_IMMUTABLE)
