"""The album SOURCES in README §7 order: MusicBrainz → Wikidata, plus Cover Art Archive for
covers only. MusicBrainz details carry the runtime, so albums have no separate length SOURCE."""

from mediary.config import ApiKeys
from mediary.library.enums import Medium
from mediary.metadata.coverartarchive import CoverArtArchiveClient
from mediary.metadata.http import HttpClient
from mediary.metadata.musicbrainz import MusicBrainzClient
from mediary.metadata.types import MetadataSource
from mediary.metadata.wikidata import WikidataClient


def album_match_sources(http: HttpClient, keys: ApiKeys) -> list[MetadataSource]:
    """The SOURCES an album WORK is matched against, in order."""
    return [MusicBrainzClient(http), WikidataClient(http, Medium.ALBUM)]


def album_cover_sources(http: HttpClient, keys: ApiKeys) -> list[MetadataSource]:
    """SOURCES asked only for cover images (by another SOURCE's ID, `id_source`)."""
    return [CoverArtArchiveClient()]
