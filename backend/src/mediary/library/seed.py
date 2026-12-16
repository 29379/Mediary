"""Idempotent seeding of reference data into the database."""

import tomllib
from importlib import resources

from sqlalchemy import select
from sqlalchemy.orm import Session

from mediary.library.models import Platform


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
