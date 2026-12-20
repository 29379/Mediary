"""Loads `defaults/metadata_sources.toml`: the per-SOURCE client settings."""

import tomllib
from functools import cache
from importlib import resources
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, PositiveInt


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ImageTemplate(_Frozen):
    kind: str
    url: str
    width: PositiveInt | None = None
    height: PositiveInt | None = None


class SteamSettings(_Frozen):
    search_url: str
    details_url: str
    owned_games_url: str
    language: str
    country: str
    types: tuple[str, ...]
    max_screenshots: NonNegativeInt
    header_position: Literal["first", "last"] = "first"
    images: tuple[ImageTemplate, ...] = ()


class RawgSettings(_Frozen):
    base_url: str
    max_screenshots: NonNegativeInt


class WikidataSettings(_Frozen):
    api_url: str
    sparql_url: str
    search_languages: tuple[str, ...]
    image_width: PositiveInt
    properties: dict[str, str]
    classes: dict[str, tuple[str, ...]]


class TmdbSettings(_Frozen):
    base_url: str
    image_url: str  # + size + poster path
    poster_size: str
    language: str  # titles and genres of the WORK (English)
    polish_language: str  # the translation that gives the Polish title
    image_languages: tuple[str, ...]  # posters asked for ("null" = no text on it)
    max_posters: PositiveInt


class HltbSettings(_Frozen):
    minimum_similarity: float
    host: str
    tokens_per_search: int = Field(default=3, ge=1)  # rate-limit tokens one lookup takes


class MetadataSettings(_Frozen):
    steam: SteamSettings
    rawg: RawgSettings
    wikidata: WikidataSettings
    tmdb: TmdbSettings
    hltb: HltbSettings
    # SOURCE name → days its data may be kept; an entry page opened later refreshes it (A5).
    refresh_days: dict[str, PositiveInt] = {}


@cache
def load_metadata_settings() -> MetadataSettings:
    path = resources.files("mediary.metadata").joinpath("defaults/metadata_sources.toml")
    return MetadataSettings.model_validate(tomllib.loads(path.read_text("utf-8")))
