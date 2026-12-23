"""Open Library client and the book SOURCES over recorded responses (no network).

Fixtures in `fixtures/metadata/openlibrary/` were recorded on 23/12/2026: a search for "Tolkien
The Hobbit", The Hobbit's work record (trimmed), its search-index row and its author record."""

from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

from mediary.config import ApiKeys
from mediary.library.enums import DatePrecision, Medium
from mediary.metadata import registry
from mediary.metadata.books import book_match_sources
from mediary.metadata.http import HttpClient
from mediary.metadata.openlibrary import SOURCE, OpenLibraryClient, author_keys, pages_to_hours
from mediary.metadata.search import merge_candidates
from mediary.metadata.types import SourceError, WorkCandidate
from mediary.security.ids import is_valid_id

HOBBIT = "OL27482W"
NO_KEYS = ApiKeys(rawg="", tmdb="", steam="", discogs="")
COVERS = "https://covers.openlibrary.org/b/id"
METADATA = Path(__file__).resolve().parents[2] / "src" / "mediary" / "metadata"


def _is_key_search(request: httpx.Request) -> bool:
    return request.url.path == "/search.json" and request.url.params["q"].startswith("key:")


@pytest.fixture
def ol_site(site: Any) -> Any:
    site.json(_is_key_search, "openlibrary/key_OL27482W.json")
    site.json(lambda r: r.url.path == "/search.json", "openlibrary/search_hobbit.json")
    site.json(lambda r: r.url.path == f"/works/{HOBBIT}.json", "openlibrary/work_OL27482W.json")
    site.json(lambda r: r.url.path == "/authors/OL26320A.json", "openlibrary/author_OL26320A.json")
    site.route(lambda r: httpx.Response(404, json={"error": "notfound"}))
    return site


def _no_isbn(site: Any, *candidates: WorkCandidate) -> None:
    urls = [str(request.url) for request in site.requests]
    urls += [cover.url for candidate in candidates for cover in candidate.covers]
    assert urls and not [url for url in urls if "isbn" in url.lower()]


def test_source_name_matches_wikidata_links_and_id_pattern() -> None:
    # One name for the client, the external ID (Wikidata P648), the link template, the regex.
    assert SOURCE == "openlibrary"
    assert is_valid_id(SOURCE, HOBBIT)
    # Only work OLIDs: an edition (M) or an author (A) is not a book WORK.
    assert not is_valid_id(SOURCE, "OL9375349M")
    assert not is_valid_id(SOURCE, "OL26320A")


def test_search_is_one_request_with_author_and_title(ol_site: Any, http: HttpClient) -> None:
    found = OpenLibraryClient(http).search("Tolkien The Hobbit", limit=5)

    assert len(ol_site.requests) == 1
    request = ol_site.requests[0]
    assert (request.url.params["q"], request.url.params["limit"]) == ("Tolkien The Hobbit", "5")
    assert "number_of_pages_median" in request.url.params["fields"]
    assert request.headers["user-agent"].startswith("Mediary/")
    first = found[0]
    assert (first.source, first.source_id, first.title) == (SOURCE, HOBBIT, "The Hobbit")
    assert (first.release_date, first.release_precision) == (date(1937, 1, 1), DatePrecision.YEAR)
    assert first.details["authors"] == ["J.R.R. Tolkien"]
    assert first.external_ids == {SOURCE: HOBBIT}
    assert first.length_hours == 310 / 40  # the median edition's pages at 40 pages / h
    # A display-only thumbnail built from the CoverID.
    assert [c.url for c in first.covers] == [f"{COVERS}/14627509-M.jpg"]
    assert found[1].details["authors"] == ["Charles Dixon", "Sean Deming", "J.R.R. Tolkien"]
    _no_isbn(ol_site, *found)


def test_details_read_the_work_and_its_index_row(ol_site: Any, http: HttpClient) -> None:
    hobbit = OpenLibraryClient(http).details(HOBBIT)

    assert hobbit is not None
    assert (hobbit.title, hobbit.year, hobbit.details["authors"]) == (
        "The Hobbit",
        1937,
        ["J.R.R. Tolkien"],
    )
    assert hobbit.length_hours == 310 / 40
    # The cover candidates come from the work's CoverIDs, at the large size.
    assert [(c.url, c.kind) for c in hobbit.covers] == [(f"{COVERS}/14627509-L.jpg", "cover")]
    paths = [request.url.path for request in ol_site.requests]
    assert paths == [f"/works/{HOBBIT}.json", "/search.json"]  # no author request needed
    _no_isbn(ol_site, hobbit)


def test_details_fall_back_to_author_records_and_the_publish_date(
    site: Any, http: HttpClient, fixture_json: Any
) -> None:
    # A work the search index doesn't have yet: names from the author record, the year from
    # the work's own first_publish_date ("January 1938").
    site.json(_is_key_search, {"docs": []})
    site.json(lambda r: r.url.path == f"/works/{HOBBIT}.json", "openlibrary/work_OL27482W.json")
    site.json(lambda r: r.url.path == "/authors/OL26320A.json", "openlibrary/author_OL26320A.json")

    hobbit = OpenLibraryClient(http).details(HOBBIT)

    assert hobbit is not None
    assert hobbit.details["authors"] == ["J.R.R. Tolkien"]
    assert (hobbit.release_date, hobbit.length_hours) == (date(1938, 1, 1), None)
    assert author_keys(fixture_json("openlibrary/work_OL27482W.json")) == ["OL26320A"]


def test_details_follow_a_merged_work_once(site: Any, http: HttpClient) -> None:
    redirect = {
        "key": "/works/OL1W",
        "type": {"key": "/type/redirect"},
        "location": f"/works/{HOBBIT}",
    }
    site.json(lambda r: r.url.path == "/works/OL1W.json", redirect)
    site.json(_is_key_search, "openlibrary/key_OL27482W.json")
    site.json(lambda r: r.url.path == f"/works/{HOBBIT}.json", "openlibrary/work_OL27482W.json")

    hobbit = OpenLibraryClient(http).details("OL1W")

    assert hobbit is not None and hobbit.source_id == HOBBIT
    assert site.requests[-1].url.params["q"] == f"key:/works/{HOBBIT}"


def test_details_refuse_a_malformed_id_without_a_request(ol_site: Any, http: HttpClient) -> None:
    client = OpenLibraryClient(http)
    assert client.details("OL27482M") is None
    assert client.details("../OL1W") is None
    assert ol_site.requests == []


def test_details_of_an_unknown_work_are_none(ol_site: Any, http: HttpClient) -> None:
    assert OpenLibraryClient(http).details("OL999999999W") is None


def test_a_failing_search_is_a_source_error_without_the_url(site: Any, http: HttpClient) -> None:
    site.route(lambda r: httpx.Response(500))
    with pytest.raises(SourceError) as error:
        OpenLibraryClient(http).search("Dune")
    assert "openlibrary.org" not in str(error.value)


def test_pages_convert_with_pages_per_hour() -> None:
    assert pages_to_hours(400) == 10  # 400 pages at the default 40 pages / h
    assert pages_to_hours(None) is None


def test_no_isbn_url_in_the_client_or_its_settings() -> None:
    # README §7: covers by OLID / CoverID only; an ISBN lookup is capped at 100 / 5 min.
    client = (METADATA / "openlibrary.py").read_text("utf-8")
    settings = (METADATA / "defaults" / "metadata_sources.toml").read_text("utf-8")
    section = settings.split("[openlibrary]")[1].split("\n[")[0]
    assert "/isbn/" not in client and "isbn" not in section.lower()


def test_book_sources_and_registry(http: HttpClient) -> None:
    assert [s.name for s in book_match_sources(http, NO_KEYS)] == [SOURCE, "wikidata"]
    assert [s.name for s in registry.match_sources(Medium.BOOK, http, NO_KEYS)] == [
        SOURCE,
        "wikidata",
    ]
    assert registry.length_source(Medium.BOOK, http) is None
    assert Medium.BOOK in registry.SOURCE_MEDIA


def test_open_library_and_wikidata_hits_merge_with_the_author() -> None:
    library = WorkCandidate(
        SOURCE,
        HOBBIT,
        "The Hobbit",
        external_ids={SOURCE: HOBBIT},
        details={"authors": ["J.R.R. Tolkien"]},
    )
    wikidata = WorkCandidate(
        "wikidata",
        "Q74287",
        "The Hobbit",
        polish_title="Hobbit, czyli tam i z powrotem",
        external_ids={"wikidata": "Q74287", SOURCE: HOBBIT},
    )

    [hit] = merge_candidates([[library], [wikidata]], "authors")

    assert hit.sources == (SOURCE, "wikidata")
    assert hit.polish_title == "Hobbit, czyli tam i z powrotem"
    assert hit.creators == ("J.R.R. Tolkien",)
