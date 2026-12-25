"""The game SOURCES in README §7 order: Steam → RAWG → Wikidata, plus HLTB for length."""

from mediary.config import ApiKeys
from mediary.library.enums import Medium
from mediary.metadata.hltb import HltbClient
from mediary.metadata.http import HttpClient
from mediary.metadata.rawg import RawgClient
from mediary.metadata.steam import SteamClient
from mediary.metadata.steamgriddb import SteamGridDbClient
from mediary.metadata.types import MetadataSource
from mediary.metadata.wikidata import WikidataClient


def game_match_sources(http: HttpClient, keys: ApiKeys) -> list[MetadataSource]:
    """The SOURCES a game WORK is matched against, in order."""
    return [SteamClient(http), RawgClient(http, keys.rawg), WikidataClient(http, Medium.GAME)]


def game_cover_sources(http: HttpClient, keys: ApiKeys) -> list[MetadataSource]:
    """SOURCES asked only for cover images: SteamGridDB (box-art-style grids, ADR-0021)."""
    return [SteamGridDbClient(http, keys.steam_grid_db)]


def game_length_source(http: HttpClient) -> MetadataSource:
    return HltbClient(http)


def game_sources(http: HttpClient, keys: ApiKeys) -> list[MetadataSource]:
    return [*game_match_sources(http, keys), game_length_source(http)]
