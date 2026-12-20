"""Idempotent seeding of reference data into the database."""

import tomllib
from importlib import resources

from sqlalchemy import select
from sqlalchemy.orm import Session

from mediary.library.enums import PeriodKind
from mediary.library.models import Period, Platform
from mediary.library.period_settings import load_period_settings


def default_platform_names() -> list[str]:
    text = resources.files("mediary.library").joinpath("defaults/platforms.toml").read_text("utf-8")
    names: list[str] = tomllib.loads(text)["names"]
    return names


def seed_platforms(db: Session) -> list[str]:
    """Add the default PLATFORMS that are missing. Returns the names added."""
    existing = set(db.scalars(select(Platform.name)))
    added = [name for name in default_platform_names() if name not in existing]
    db.add_all(Platform(name=name) for name in added)
    return added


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
