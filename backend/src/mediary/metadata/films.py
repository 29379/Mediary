"""The film SOURCES in README §7 order: TMDB → Wikidata. TMDB details carry the runtime, so
films have no separate length SOURCE."""

from mediary.config import ApiKeys
from mediary.library.enums import Medium
from mediary.metadata.http import HttpClient
from mediary.metadata.tmdb import TmdbClient
from mediary.metadata.types import MetadataSource
from mediary.metadata.wikidata import WikidataClient


def film_match_sources(http: HttpClient, keys: ApiKeys) -> list[MetadataSource]:
    """The SOURCES a film WORK is matched against, in order."""
    return [TmdbClient(http, keys.tmdb), WikidataClient(http, Medium.FILM)]
