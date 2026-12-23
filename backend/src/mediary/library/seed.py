"""Idempotent seeding of reference data into the database."""

import tomllib
from importlib import resources

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from mediary.library.enums import CopyFormat, HardwareState, Medium, PeriodKind, PlatformKind
from mediary.library.models import Period, Platform
from mediary.library.period_settings import load_period_settings


class DefaultPlatform(BaseModel):
    """A seeded PLATFORM (defaults/platforms.toml)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    media: tuple[Medium, ...] = ()
    format: CopyFormat | None = None
    kind: PlatformKind = PlatformKind.PLATFORM
    drm_free: bool = False
    hardware_state: HardwareState | None = None


ANY_PLATFORM = "Any platform"


def default_platforms() -> list[DefaultPlatform]:
    text = resources.files("mediary.library").joinpath("defaults/platforms.toml").read_text("utf-8")
    return [DefaultPlatform.model_validate(row) for row in tomllib.loads(text)["platform"]]


def default_platform_names() -> list[str]:
    return [platform.name for platform in default_platforms()]


def seed_platforms(db: Session) -> list[str]:
    """Add the default PLATFORMS that are missing (by name; an existing one is left as the user
    has it). Returns the names added."""
    existing = set(db.scalars(select(Platform.name)))
    added = [platform for platform in default_platforms() if platform.name not in existing]
    db.add_all(
        Platform(
            name=p.name,
            media=[m.value for m in p.media],
            format=p.format,
            kind=p.kind,
            drm_free=p.drm_free,
            hardware_state=p.hardware_state,
        )
        for p in added
    )
    return [platform.name for platform in added]


def seed_periods(db: Session) -> list[str]:
    """Add the fixed PERIOD buckets that are missing and keep their dates in step with
    defaults/periods.toml. Returns the names added or changed."""
    existing = {period.name: period for period in db.scalars(select(Period))}
    changed: list[str] = []
    for bucket in load_period_settings().buckets:
        period = existing.get(bucket.name)
        if period is None:
            db.add(
                Period(
                    name=bucket.name,
                    kind=PeriodKind.CUSTOM,
                    start_date=bucket.start,
                    end_date=bucket.end,
                )
            )
            changed.append(bucket.name)
        elif (period.start_date, period.end_date) != (bucket.start, bucket.end):
            period.start_date, period.end_date = bucket.start, bucket.end
            changed.append(bucket.name)
    return changed
