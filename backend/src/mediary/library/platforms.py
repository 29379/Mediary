"""PLATFORM editing (stage 31): platforms, formats, hardware and stores (README §5).

Functions change the session they are given and flush; the caller commits. The delete rule:
a PLATFORM that a COPY, a SESSION or a want line uses is never deleted (`PlatformInUseError`,
409 in the API), so nothing is reassigned behind the user's back; they move those first.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from mediary.library.enums import CopyFormat, HardwareState, Medium, PlatformKind
from mediary.library.models import Copy, EntrySession, Platform, WantLine
from mediary.shopping.models import ShoppingItem

PLATFORM_FIELDS = frozenset({"name", "media", "format", "kind", "drm_free", "hardware_state"})


class PlatformNotFoundError(LookupError):
    pass


class PlatformNameTakenError(ValueError):
    pass


@dataclass(frozen=True)
class PlatformUsage:
    copies: int
    sessions: int
    want_lines: int
    shopping_items: int = 0  # hardware on the SHOPPING LIST (stage 32)

    @property
    def total(self) -> int:
        return self.copies + self.sessions + self.want_lines + self.shopping_items


class PlatformInUseError(ValueError):
    def __init__(self, name: str, usage: PlatformUsage) -> None:
        super().__init__(
            f"{name} is in use ({usage.copies} copies, {usage.sessions} sessions,"
            f" {usage.want_lines} want lines, {usage.shopping_items} shopping items);"
            " move or remove them first"
        )
        self.usage = usage


def get_platform(db: Session, platform_id: uuid.UUID) -> Platform:
    platform = db.get(Platform, platform_id)
    if platform is None:
        raise PlatformNotFoundError("platform not found")
    return platform


def usage_counts(db: Session) -> dict[uuid.UUID, PlatformUsage]:
    """How many COPIES, SESSIONS, want lines and shopping items use each PLATFORM (four
    queries)."""

    def count(column: Any) -> dict[uuid.UUID, int]:
        query = select(column, func.count()).where(column.is_not(None)).group_by(column)
        return dict(db.execute(query).all())

    copies = count(Copy.platform_id)
    sessions = count(EntrySession.platform_id)
    lines = count(WantLine.platform_id)
    items = count(ShoppingItem.platform_id)
    ids = set(copies) | set(sessions) | set(lines) | set(items)
    return {
        i: PlatformUsage(copies.get(i, 0), sessions.get(i, 0), lines.get(i, 0), items.get(i, 0))
        for i in ids
    }


def _normalise(values: Mapping[str, Any], kind: PlatformKind) -> dict[str, Any]:
    """Clean the fields: a trimmed name, MEDIUM values, and the per-kind rules (only hardware
    has an owned / wanted state, defaulting to owned; only a store is DRM-free; a store implies
    digital; a platform or format must imply physical or digital; hardware and "Either" (kind
    any) imply none)."""
    out = dict(values)
    if "name" in out:
        out["name"] = str(out["name"]).strip()
        if not out["name"]:
            raise ValueError("a platform needs a name")
    if "media" in out:
        out["media"] = list(dict.fromkeys(Medium(m).value for m in out["media"]))
    if kind is PlatformKind.HARDWARE:
        out["hardware_state"] = out.get("hardware_state") or HardwareState.OWNED
        out["drm_free"] = False
    else:
        out["hardware_state"] = None
    if kind is PlatformKind.STORE:
        out["format"] = CopyFormat.DIGITAL
    elif kind is not PlatformKind.HARDWARE:
        out["drm_free"] = False
    if kind in (PlatformKind.HARDWARE, PlatformKind.ANY):
        out["format"] = None
    elif out.get("format") is None:
        raise ValueError("a platform must imply a format: physical or digital")
    return out


def _check_name(db: Session, name: str, own_id: uuid.UUID | None) -> None:
    taken = db.scalar(select(Platform.id).where(func.lower(Platform.name) == name.lower()))
    if taken is not None and taken != own_id:
        raise PlatformNameTakenError(f"a platform named {name} already exists")


def create_platform(db: Session, values: Mapping[str, Any]) -> Platform:
    kind = PlatformKind(values.get("kind", PlatformKind.PLATFORM))
    fields = _normalise({**values, "kind": kind}, kind)
    _check_name(db, fields["name"], None)
    platform = Platform(**{k: v for k, v in fields.items() if k in PLATFORM_FIELDS})
    db.add(platform)
    db.flush()
    return platform


def update_platform(db: Session, platform: Platform, changes: Mapping[str, Any]) -> Platform:
    """Apply the given fields. A new implied format is applied to the PLATFORM's COPIES and
    want lines too (a copy on a Blu-ray is physical). Narrowing `media` leaves existing uses
    as they are (the pickers keep showing a platform an entry already uses). A PLATFORM that
    COPIES or SESSIONS use can't become "Either" (kind any), and hardware on the SHOPPING
    LIST stays hardware."""
    kind = PlatformKind(changes.get("kind", platform.kind))
    if platform.kind is PlatformKind.HARDWARE and kind is not PlatformKind.HARDWARE:
        usage = usage_counts(db).get(platform.id)
        if usage is not None and usage.shopping_items > 0:
            raise ValueError(f"{platform.name} is on the shopping list, so it stays hardware")
    if kind is PlatformKind.ANY and platform.kind is not PlatformKind.ANY:
        usage = usage_counts(db).get(platform.id)
        if usage is not None and usage.copies + usage.sessions > 0:
            raise ValueError(f"{platform.name} has copies or sessions, so it can't be Either")
    current = {
        "hardware_state": platform.hardware_state,
        "drm_free": platform.drm_free,
        "format": platform.format,
    }
    fields = _normalise({**current, **changes, "kind": kind}, kind)
    if "name" in fields:
        _check_name(db, fields["name"], platform.id)
    for key, value in fields.items():
        if key in PLATFORM_FIELDS:
            setattr(platform, key, value)
    db.flush()
    _apply_format(db, platform.id, platform.format)
    return platform


def _apply_format(db: Session, platform_id: uuid.UUID, fmt: CopyFormat | None) -> None:
    """COPIES and want lines always carry their PLATFORM's format (copies only exist on a
    PLATFORM that implies one)."""
    if fmt is not None:
        for copy in db.scalars(select(Copy).where(Copy.platform_id == platform_id)):
            copy.format = fmt
    for line in db.scalars(select(WantLine).where(WantLine.platform_id == platform_id)):
        line.format = fmt
    db.flush()


def delete_platform(db: Session, platform: Platform) -> None:
    """Delete an unused PLATFORM; one in use raises `PlatformInUseError` (the delete rule)."""
    usage = usage_counts(db).get(platform.id)
    if usage is not None and usage.total > 0:
        raise PlatformInUseError(platform.name, usage)
    db.delete(platform)
    db.flush()
