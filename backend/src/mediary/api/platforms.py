"""PLATFORM routes (thin; logic in mediary.library.platforms). Stage 31: platforms, formats,
hardware and stores. A PLATFORM in use can't be deleted (409)."""

import uuid

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from mediary.api.deps import Db
from mediary.library import platforms as service
from mediary.library.enums import CopyFormat, HardwareState, Medium, PlatformKind
from mediary.library.models import Platform
from mediary.library.service import list_platforms as all_platforms

router = APIRouter(prefix="/api/platforms", tags=["platforms"])


class PlatformOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: PlatformKind
    media: list[Medium]  # the MEDIUMS it is for; empty = any
    format: CopyFormat | None  # the format it implies; None only for hardware and Either
    drm_free: bool  # stores only (GOG)
    hardware_state: HardwareState | None  # hardware only: owned / wanted
    copies: int  # how many COPIES, SESSIONS, want lines and items use it (in use = no delete)
    sessions: int
    want_lines: int
    shopping_items: int  # hardware on the SHOPPING LIST (stage 32)


class PlatformIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: PlatformKind = PlatformKind.PLATFORM
    media: list[Medium] = []
    format: CopyFormat | None = None
    drm_free: bool = False
    hardware_state: HardwareState | None = None


class PlatformPatch(BaseModel):
    """Only the fields sent change. A platform or format always implies a format."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    kind: PlatformKind | None = None
    media: list[Medium] | None = None
    format: CopyFormat | None = None
    drm_free: bool | None = None
    hardware_state: HardwareState | None = None


class InUseOut(BaseModel):
    message: str
    copies: int
    sessions: int
    want_lines: int
    shopping_items: int


class InUseResponse(BaseModel):
    detail: InUseOut


def _out(platform: Platform, usage: service.PlatformUsage | None) -> PlatformOut:
    used = usage or service.PlatformUsage(0, 0, 0)
    return PlatformOut(
        id=platform.id,
        name=platform.name,
        kind=platform.kind,
        media=[Medium(m) for m in platform.media],
        format=platform.format,
        drm_free=platform.drm_free,
        hardware_state=platform.hardware_state,
        copies=used.copies,
        sessions=used.sessions,
        want_lines=used.want_lines,
        shopping_items=used.shopping_items,
    )


def _platform(db: Db, platform_id: uuid.UUID) -> Platform:
    try:
        return service.get_platform(db, platform_id)
    except service.PlatformNotFoundError as error:
        raise HTTPException(404, str(error)) from error


def _one(db: Db, platform: Platform) -> PlatformOut:
    return _out(platform, service.usage_counts(db).get(platform.id))


@router.get("")
def list_platforms(db: Db, medium: Medium | None = None) -> list[PlatformOut]:
    """Every PLATFORM by name, or only those for `medium`, with how much uses each."""
    usage = service.usage_counts(db)
    return [_out(p, usage.get(p.id)) for p in all_platforms(db, medium)]


@router.post("", status_code=201, responses={409: {"description": "the name is taken"}})
def create_platform(body: PlatformIn, db: Db) -> PlatformOut:
    try:
        platform = service.create_platform(db, body.model_dump())
    except service.PlatformNameTakenError as error:
        raise HTTPException(409, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return _one(db, platform)


_NOT_NULL = {"name", "kind", "media", "drm_free"}


@router.patch("/{platform_id}", responses={409: {"description": "the name is taken"}})
def update_platform(platform_id: uuid.UUID, body: PlatformPatch, db: Db) -> PlatformOut:
    platform = _platform(db, platform_id)
    changes = {
        k: v
        for k, v in body.model_dump(exclude_unset=True).items()
        if not (k in _NOT_NULL and v is None)
    }
    try:
        service.update_platform(db, platform, changes)
    except service.PlatformNameTakenError as error:
        raise HTTPException(409, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return _one(db, platform)


@router.delete("/{platform_id}", status_code=204, responses={409: {"model": InUseResponse}})
def delete_platform(platform_id: uuid.UUID, db: Db) -> Response:
    """Delete a PLATFORM no COPY, SESSION or want line uses; one in use answers 409 with the
    counts (move them to another platform first)."""
    platform = _platform(db, platform_id)
    try:
        service.delete_platform(db, platform)
    except service.PlatformInUseError as error:
        usage = error.usage
        detail = InUseOut(
            message=str(error),
            copies=usage.copies,
            sessions=usage.sessions,
            want_lines=usage.want_lines,
            shopping_items=usage.shopping_items,
        )
        raise HTTPException(409, detail.model_dump()) from error
    return Response(status_code=204)
