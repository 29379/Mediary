from datetime import date
from typing import Any

import httpx
import pytest

from mediary.library.enums import DatePrecision, Medium
from mediary.metadata.http import HttpClient
from mediary.metadata.settings import load_metadata_settings
from mediary.metadata.wikidata import WikidataClient, build_query, parse_item


def is_search(language: str):  # type: ignore[no-untyped-def]
    return lambda r: (
        r.url.params.get("action") == "wbsearchentities"
        and (r.url.params.get("language") == language)
    )


@pytest.fixture
def wikidata_site(site: Any) -> Any:
    site.json(is_search("en"), "wikidata/search_en.json")
    site.json(is_search("pl"), "wikidata/search_pl.json")
    site.json(lambda r: r.url.host == "query.wikidata.org", "wikidata/sparql_outer_wilds.json")
    return site


def test_search_keeps_only_games(wikidata_site: Any, http: HttpClient) -> None:
    found = WikidataClient(http, Medium.GAME).search("Outer Wilds")

    # The "solar system" hit is not a video game (or edition / expansion).
    assert [c.source_id for c in found] == ["Q19631660", "Q108827615", "Q110853997"]
    hosts = [r.url.host for r in wikidata_site.requests]
    assert hosts == ["www.wikidata.org", "www.wikidata.org", "query.wikidata.org"]
    query = wikidata_site.requests[2].url.params["query"]
    for qid in ("Q19631660", "Q125279578", "Q108827615", "Q110853997"):
        assert f"wd:{qid}" in query


def test_search_parses_ids_dates_and_labels(wikidata_site: Any, http: HttpClient) -> None:
    game = WikidataClient(http, Medium.GAME).search("Outer Wilds")[0]

    assert game.title == "Outer Wilds"
    assert game.polish_title is None  # same as the English label
    # The earliest of several publication dates.
    assert (game.release_date, game.release_precision) == (date(2019, 5, 28), DatePrecision.DAY)
    assert game.external_ids == {
        "wikidata": "Q19631660",
        "steam": "753640",
        "igdb": "outer-wilds",
        "rawg": "outer-wilds",
        "hltb": "57527",
        "imdb": "tt10949454",
    }
    assert game.details["instance_of"] == ["Q7889"]


def test_search_limit(wikidata_site: Any, http: HttpClient) -> None:
    assert len(WikidataClient(http, Medium.GAME).search("Outer Wilds", limit=1)) == 1
    assert wikidata_site.requests[0].url.params["limit"] == "2"


def test_details_by_qid(wikidata_site: Any, http: HttpClient) -> None:
    item = WikidataClient(http, Medium.GAME).details("Q108827615")
    assert item is not None
    assert item.title == "Outer Wilds: Echoes of the Eye"
    assert item.external_ids["steam"] == "1622100"


def test_details_rejects_a_bad_id_without_a_request(site: Any, http: HttpClient) -> None:
    assert WikidataClient(http, Medium.GAME).details("Q1 } DROP") is None
    assert site.requests == []


def test_no_hits_means_no_sparql_request(site: Any, http: HttpClient) -> None:
    site.json(lambda r: r.url.host == "www.wikidata.org", {"search": []})
    assert WikidataClient(http, Medium.GAME).search("zzzz") == []
    assert all(r.url.host == "www.wikidata.org" for r in site.requests)


def test_query_maps_every_configured_property() -> None:
    settings = load_metadata_settings().wikidata
    query = build_query(["Q1"], settings)
    for key, prop in settings.properties.items():
        assert f'("{key}" wdt:{prop})' in query
    for prop in ("P1733", "P5794", "P4947", "P4983", "P436", "P648", "P5032", "P345"):
        assert prop in settings.properties.values()


def test_polish_label_and_image() -> None:
    rows = [
        ("label:en", "The Witcher 3: Wild Hunt", None),
        ("label:pl", "Wiedźmin 3: Dziki Gon", None),
        (
            "image",
            "http://commons.wikimedia.org/wiki/Special:FilePath/Witcher%203%20logo.png",
            None,
        ),
        ("instance_of", "http://www.wikidata.org/entity/Q7889", None),
        ("released", "2015-05-00T00:00:00Z", "10"),
    ]
    item = parse_item("Q11", rows, load_metadata_settings().wikidata, Medium.GAME)

    assert item.polish_title == "Wiedźmin 3: Dziki Gon"
    assert (item.release_date, item.release_precision) == (date(2015, 5, 1), DatePrecision.MONTH)
    (image,) = item.covers
    assert image.url == (
        "https://commons.wikimedia.org/wiki/Special:FilePath/Witcher%203%20logo.png?width=1200"
    )
    assert httpx.URL(image.url).host == "commons.wikimedia.org"


def test_keeps_only_the_medium_s_external_ids() -> None:
    """K.19: a game's item may link its soundtrack's MusicBrainz release group."""
    rows = [
        ("label:en", "Super Mario Odyssey", None),
        ("steam", "123", None),
        ("musicbrainz_release_group", "6b4f2b55-7f5e-4f0e-9a3c-2a3c1f0e9b11", None),
        ("tmdb_movie", "999", None),
        ("instance_of", "http://www.wikidata.org/entity/Q7889", None),
    ]
    settings = load_metadata_settings().wikidata

    game = parse_item("Q22", rows, settings, Medium.GAME)
    album = parse_item("Q22", rows, settings, Medium.ALBUM)

    assert game.external_ids == {"wikidata": "Q22", "steam": "123"}
    assert set(album.external_ids) == {"wikidata", "musicbrainz_release_group"}


def test_every_medium_lists_known_id_keys() -> None:
    settings = load_metadata_settings().wikidata
    assert set(settings.medium_ids) == {medium.value for medium in Medium}
    for keys in settings.medium_ids.values():
        assert set(keys) <= set(settings.properties)
