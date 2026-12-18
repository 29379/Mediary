"""Per-site settings of the saved-page IMPORTERS (`defaults/saved_pages.toml`)."""

import tomllib
from functools import cache
from importlib import resources
from typing import Literal

from pydantic import BaseModel, ConfigDict


class RatingRule(BaseModel):
    """Where a score may be: `regex` group 1 is the number."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: Literal["attr", "text"]
    regex: str
    class_hint: str = ""  # only inside an element whose class contains this


class SiteSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    label: str
    game_link: str  # regex over a link's href; group 1 = the site's game id
    scale_min: float
    scale_max: float
    zero_unrated: bool = False  # a 0 means "no score"
    external_source: str = ""  # the WORK external-ID source the game id is, if any
    rating_attributes: tuple[str, ...] = ("alt", "title", "aria-label")
    rating_rules: tuple[RatingRule, ...]


class SavedPagesSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    file_patterns: tuple[str, ...]
    sites: dict[str, SiteSpec]


@cache
def load_saved_pages_settings() -> SavedPagesSettings:
    path = resources.files("mediary.imports.saved_pages").joinpath("defaults/saved_pages.toml")
    raw = tomllib.loads(path.read_text("utf-8"))
    sites = {name: {"name": name, **site} for name, site in raw.pop("sites").items()}
    return SavedPagesSettings.model_validate({**raw, "sites": sites})


def site_spec(name: str) -> SiteSpec:
    return load_saved_pages_settings().sites[name]
