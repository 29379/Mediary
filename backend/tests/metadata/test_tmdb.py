from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest

from mediary.library.enums import DatePrecision
from mediary.metadata.http import HttpClient
from mediary.metadata.tmdb import SOURCE, TmdbClient
from mediary.metadata.types import SourceError, fetched_on_key

KEY = "secret-tmdb-key"


@pytest.fixture
def tmdb_site(site: Any) -> Any:
    site.json(lambda r: r.url.path == "/3/search/movie", "tmdb/search_arrival.json")
    site.json(lambda r: r.url.path == "/3/movie/329865", "tmdb/movie_329865.json")
    site.json(lambda r: r.url.path == "/3/movie/9999001", "tmdb/movie_9999001.json")
    site.route(lambda r: httpx.Response(404, json={"status_code": 34}))
    return site


def test_disabled_without_a_key(tmdb_site: Any, http: HttpClient) -> None:
    client = TmdbClient(http, " ")

    assert client.disabled_reason is not None
    assert "TMDB key" in client.disabled_reason
    assert client.search("Arrival") == []
    assert client.details("329865") is None
    assert tmdb_site.requests == []


def test_source_name_matches_wikidata_and_links() -> None:
    # adding_a_medium.md F4: one name for the client, the external ID and the credit.
    assert SOURCE == "tmdb_movie"


def test_search_fetches_details_per_hit(tmdb_site: Any, http: HttpClient) -> None:
    found = TmdbClient(http, KEY).search("Arrival")

    assert [c.source_id for c in found] == ["329865", "9999001"]
    params = tmdb_site.requests[0].url.params
    assert (params["query"], params["language"], params["api_key"]) == ("Arrival", "en-US", KEY)
    details = tmdb_site.requests[1].url.params
    assert details["append_to_response"] == "credits,external_ids,translations,images"
    assert details["include_image_language"] == "en,pl,null"
    unknown = found[1]
    assert (unknown.release_date, unknown.length_hours, unknown.covers) == (None, None, ())
    assert unknown.external_ids == {SOURCE: "9999001"}


def test_search_by_year_puts_that_year_first(site: Any, http: HttpClient) -> None:
    """Round 4, S27.6: a Polish film under its English title is found by its year."""
    search = "/3/search/movie"
    site.json(
        lambda r: r.url.path == search and r.url.params.get("year") == "2016",
        {"results": [{"id": 9999001}]},
    )
    site.json(lambda r: r.url.path == search, {"results": [{"id": 329865}, {"id": 9999001}]})
    site.json(lambda r: r.url.path == "/3/movie/329865", "tmdb/movie_329865.json")
    site.json(lambda r: r.url.path == "/3/movie/9999001", "tmdb/movie_9999001.json")
    client = TmdbClient(http, KEY)

    assert [c.source_id for c in client.search("Arrival", year=2016)] == ["9999001", "329865"]
    assert [c.source_id for c in client.search("Arrival", limit=1, year=2016)] == ["9999001"]
    searches = [r for r in site.requests if r.url.path == search]
    assert [r.url.params.get("year") for r in searches[:2]] == ["2016", None]


def test_details_parse_the_film(tmdb_site: Any, http: HttpClient) -> None:
    film = TmdbClient(http, KEY).details("329865")

    assert film is not None
    assert (film.title, film.polish_title, film.aliases) == ("Arrival", "Nowy początek", ())
    assert (film.release_date, film.release_precision) == (date(2016, 11, 10), DatePrecision.DAY)
    assert film.external_ids == {SOURCE: "329865", "imdb": "tt2543164", "wikidata": "Q20022969"}
    assert film.length_hours == pytest.approx(116 / 60)
    assert film.details["directors"] == ["Denis Villeneuve"]
    assert film.details["genres"] == ["Drama", "Science Fiction"]
    assert film.details["runtime"] == 116
    # The cache stamps the fetch in UTC (so between local midnight and 01:00 it is yesterday).
    assert film.details[fetched_on_key(SOURCE)] == datetime.now(UTC).date().isoformat()
    # The main poster first, no repeats, capped at max_posters (3), all at the w780 size.
    assert [(c.kind, c.url) for c in film.covers] == [
        ("poster", "https://image.tmdb.org/t/p/w780/x2FJsf1ElAgr63Y3PNPtJrcmpoe.jpg"),
        ("poster", "https://image.tmdb.org/t/p/w780/pl-poster.jpg"),
        ("poster", "https://image.tmdb.org/t/p/w780/textless.jpg"),
    ]


def test_unknown_or_malformed_ids_are_none(tmdb_site: Any, http: HttpClient) -> None:
    client = TmdbClient(http, KEY)
    assert client.details("123") is None
    assert client.details("tt2543164") is None  # not a TMDB id: no request
    assert [r.url.path for r in tmdb_site.requests] == ["/3/movie/123"]


def test_the_key_never_reaches_errors_or_the_cache(
    site: Any, http: HttpClient, tmp_path: Any
) -> None:
    site.route(lambda r: httpx.Response(401, json={"status_code": 7}))

    with pytest.raises(SourceError) as error:
        TmdbClient(http, KEY).search("Arrival")
    assert KEY not in str(error.value)
    assert str(error.value) == "tmdb_movie: HTTP 401"
    cached = [p.read_text("utf-8") for p in (tmp_path / "cache").rglob("*.json")]
    assert all(KEY not in text for text in cached)
