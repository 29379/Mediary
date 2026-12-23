"""The book SOURCES in README §7 order: Open Library → Wikidata. Open Library's search row
carries the median page count, so books have no separate length SOURCE."""

from mediary.config import ApiKeys
from mediary.library.enums import Medium
from mediary.metadata.http import HttpClient
from mediary.metadata.openlibrary import OpenLibraryClient
from mediary.metadata.types import MetadataSource
from mediary.metadata.wikidata import WikidataClient


def book_match_sources(http: HttpClient, keys: ApiKeys) -> list[MetadataSource]:
    """The SOURCES a book WORK is matched against, in order."""
    return [OpenLibraryClient(http), WikidataClient(http, Medium.BOOK)]
