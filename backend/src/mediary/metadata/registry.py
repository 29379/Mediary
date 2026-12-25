"""The SOURCES of each MEDIUM, in one place: search, QUICK-ADD, enrichment, the cover pipeline
and the CLI all read them from here (`local_files/architecture/adding_a_medium.md`). A MEDIUM
missing here has no SOURCES yet: it can't be searched, quick-added or enriched."""

from collections.abc import Callable
from dataclasses import dataclass

from mediary.config import ApiKeys
from mediary.library.enums import Medium
from mediary.metadata.albums import album_cover_sources, album_match_sources
from mediary.metadata.books import book_match_sources
from mediary.metadata.films import film_match_sources
from mediary.metadata.games import game_cover_sources, game_length_source, game_match_sources
from mediary.metadata.http import HttpClient
from mediary.metadata.tv import tv_match_sources
from mediary.metadata.types import MetadataSource

type MatchFactory = Callable[[HttpClient, ApiKeys], list[MetadataSource]]
type LengthFactory = Callable[[HttpClient], MetadataSource]
type CoverFactory = Callable[[HttpClient, ApiKeys], list[MetadataSource]]


@dataclass(frozen=True)
class MediumSources:
    match: MatchFactory  # searched and matched against, in order
    length: LengthFactory | None = None  # a separate SOURCE for LENGTH (games: HLTB)
    # SOURCES asked only by the cover pipeline (albums: Cover Art Archive; games: SteamGridDB);
    # never searched by enrichment.
    covers: CoverFactory | None = None


MEDIUM_SOURCES: dict[Medium, MediumSources] = {
    Medium.GAME: MediumSources(game_match_sources, game_length_source, game_cover_sources),
    Medium.FILM: MediumSources(film_match_sources),
    Medium.BOOK: MediumSources(book_match_sources),
    Medium.ALBUM: MediumSources(album_match_sources, covers=album_cover_sources),
    Medium.TV: MediumSources(tv_match_sources),
}

SOURCE_MEDIA = frozenset(MEDIUM_SOURCES)


def match_sources(medium: Medium, http: HttpClient, keys: ApiKeys) -> list[MetadataSource]:
    sources = MEDIUM_SOURCES.get(medium)
    return sources.match(http, keys) if sources else []


def length_source(medium: Medium, http: HttpClient) -> MetadataSource | None:
    sources = MEDIUM_SOURCES.get(medium)
    return sources.length(http) if sources and sources.length else None


def all_sources(medium: Medium, http: HttpClient, keys: ApiKeys) -> list[MetadataSource]:
    length = length_source(medium, http)
    return [*match_sources(medium, http, keys), *([length] if length else [])]


def cover_only_sources(medium: Medium, http: HttpClient, keys: ApiKeys) -> list[MetadataSource]:
    sources = MEDIUM_SOURCES.get(medium)
    return sources.covers(http, keys) if sources and sources.covers else []
