"""The TV SOURCES in README §7 order: TMDB TV → TVmaze → Wikidata. TMDB needs the key; without
it (or without a hit) TVmaze answers. Both carry seasons, episodes and the episode runtime, so
TV has no separate length SOURCE (LENGTH = episodes x episode runtime, in minutes)."""

from mediary.config import ApiKeys
from mediary.library.enums import Medium
from mediary.metadata.http import HttpClient
from mediary.metadata.tmdb import TmdbClient
from mediary.metadata.tvmaze import TvmazeClient
from mediary.metadata.types import MetadataSource
from mediary.metadata.wikidata import WikidataClient


def tv_match_sources(http: HttpClient, keys: ApiKeys) -> list[MetadataSource]:
    """The SOURCES a TV WORK is matched against, in order."""
    return [
        TmdbClient(http, keys.tmdb, kind="tv"),
        TvmazeClient(http),
        WikidataClient(http, Medium.TV),
    ]
