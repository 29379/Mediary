"""Loads `defaults/metadata_sources.toml`: the per-SOURCE client settings."""

import tomllib
from functools import cache
from importlib import resources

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
    images: tuple[ImageTemplate, ...] = ()
    # Cover image kinds in the order they are tried ("header" or an `images` kind); a kind not
    # listed goes after the listed ones, screenshots always last.
    order: tuple[str, ...] = ()


class RawgSettings(_Frozen):
    base_url: str
    max_screenshots: NonNegativeInt


class WikidataSettings(_Frozen):
    api_url: str
    sparql_url: str
    search_languages: tuple[str, ...]
    image_width: PositiveInt
    properties: dict[str, str]
    # MEDIUM → the external-id keys (of `properties`) a hit of that medium may carry (K.19).
    medium_ids: dict[str, tuple[str, ...]]
    classes: dict[str, tuple[str, ...]]


class TmdbSettings(_Frozen):
    base_url: str
    image_url: str  # + size + poster path
    poster_size: str
    language: str  # titles and genres of the WORK (English)
    polish_language: str  # the translation that gives the Polish title
    image_languages: tuple[str, ...]  # posters asked for ("null" = no text on it)
    max_posters: PositiveInt


class MusicBrainzSettings(_Frozen):
    base_url: str
    release_status: str  # the releases a release group's track count / runtime come from
    max_releases: PositiveInt
    max_genres: PositiveInt
    excluded_primary_types: tuple[str, ...]  # search hits of these types are dropped


class GridShape(_Frozen):
    kind: str  # the CoverCandidate kind, e.g. grid_landscape
    dimensions: tuple[str, ...]  # SteamGridDB sizes of this shape ("920x430")


class SteamGridDbSettings(_Frozen):
    base_url: str
    max_images: PositiveInt
    mimes: tuple[str, ...]
    shapes: tuple[GridShape, ...]  # tried in this order


class CoverArtArchiveSettings(_Frozen):
    base_url: str
    cover_size: str  # front-<size>: the cover candidate
    thumbnail_size: str  # front-<size>: a search hit's picture


class OpenLibrarySettings(_Frozen):
    base_url: str
    covers_url: str  # + CoverID + "-" + size + ".jpg" (covers by CoverID only, never by ISBN)
    cover_size: str  # the cover candidates
    thumbnail_size: str  # a search hit's picture
    max_covers: PositiveInt
    max_authors: PositiveInt  # author records read when the search index lacks the names
    search_fields: tuple[str, ...]


class TvmazeSettings(_Frozen):
    base_url: str
    max_search: PositiveInt  # search hits completed with their details (one request each)


class HltbSettings(_Frozen):
    minimum_similarity: float
    host: str
    tokens_per_search: int = Field(default=3, ge=1)  # rate-limit tokens one lookup takes


class MetadataSettings(_Frozen):
    steam: SteamSettings
    rawg: RawgSettings
    wikidata: WikidataSettings
    tmdb: TmdbSettings
    musicbrainz: MusicBrainzSettings
    coverartarchive: CoverArtArchiveSettings
    steamgriddb: SteamGridDbSettings
    openlibrary: OpenLibrarySettings
    tvmaze: TvmazeSettings
    hltb: HltbSettings
    # SOURCE name → days its data may be kept; an entry page opened later refreshes it (A5).
    refresh_days: dict[str, PositiveInt] = {}


@cache
def load_metadata_settings() -> MetadataSettings:
    path = resources.files("mediary.metadata").joinpath("defaults/metadata_sources.toml")
    return MetadataSettings.model_validate(tomllib.loads(path.read_text("utf-8")))
