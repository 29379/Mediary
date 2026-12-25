"""MusicBrainz and Cover Art Archive clients over recorded responses (no network).

Fixtures in `fixtures/metadata/musicbrainz/` were recorded on 23/12/2026 for "Radiohead OK
Computer" (search, release-group lookup, official releases with recordings)."""

from datetime import date
from typing import Any

import httpx
import pytest

from mediary.config import ApiKeys
from mediary.library.enums import DatePrecision, Medium
from mediary.metadata import registry
from mediary.metadata.albums import album_match_sources
from mediary.metadata.coverartarchive import CoverArtArchiveClient
from mediary.metadata.http import HttpClient
from mediary.metadata.musicbrainz import (
    SOURCE,
    MusicBrainzClient,
    artist_credit,
    artist_names,
    representative_tracks,
)
from mediary.metadata.search import merge_candidates
from mediary.metadata.types import SourceError, WorkCandidate, id_source

OK_COMPUTER = "b1392450-e666-3926-a536-22c65f834433"
NO_KEYS = ApiKeys(rawg="", tmdb="", steam="", discogs="")
CAA = "https://coverartarchive.org/release-group"


@pytest.fixture
def mb_site(site: Any) -> Any:
    site.json(lambda r: r.url.path == "/ws/2/release-group", "musicbrainz/search_ok_computer.json")
    site.json(
        lambda r: r.url.path == f"/ws/2/release-group/{OK_COMPUTER}",
        f"musicbrainz/release_group_{OK_COMPUTER}.json",
    )
    site.json(
        lambda r: (
            r.url.path == "/ws/2/release" and r.url.params.get("release-group") == OK_COMPUTER
        ),
        f"musicbrainz/releases_{OK_COMPUTER}.json",
    )
    site.route(lambda r: httpx.Response(404, json={"error": "Not Found"}))
    return site


def test_source_name_matches_wikidata_links_and_id_pattern() -> None:
    # One name for the client, the external ID (Wikidata P436), the link template, the regex.
    assert SOURCE == "musicbrainz_release_group"


def test_search_is_one_request_with_artist_and_title(mb_site: Any, http: HttpClient) -> None:
    found = MusicBrainzClient(http).search("Radiohead OK Computer", limit=5)

    assert len(mb_site.requests) == 1
    params = mb_site.requests[0].url.params
    # Indexed search (dismax): artist and title words both count, no Lucene syntax.
    assert (params["query"], params["dismax"], params["limit"], params["fmt"]) == (
        "Radiohead OK Computer",
        "true",
        "10",  # twice the limit: singles are dropped afterwards
        "json",
    )
    assert mb_site.requests[0].headers["user-agent"].startswith("Mediary/")
    first = found[0]
    assert (first.source, first.source_id, first.title) == (SOURCE, OK_COMPUTER, "OK Computer")
    assert (first.release_date, first.release_precision) == (date(1997, 5, 21), DatePrecision.DAY)
    assert first.details["artists"] == ["Radiohead"]
    assert first.details["artist_credit"] == "Radiohead"
    assert first.details["kind"] == "Album"
    assert "tracks" not in first.details and first.length_hours is None
    assert first.external_ids == {SOURCE: OK_COMPUTER}
    # A display-only thumbnail from Cover Art Archive for the search card.
    assert [c.url for c in first.covers] == [f"{CAA}/{OK_COMPUTER}/front-250"]
    year_only = next(c for c in found if c.title == "Leftover Computer")
    assert (year_only.release_date, year_only.release_precision) == (
        date(1997, 1, 1),
        DatePrecision.YEAR,
    )
    assert year_only.details["secondary_types"] == ["Compilation"]


def test_details_read_tracks_runtime_genres_and_wikidata(mb_site: Any, http: HttpClient) -> None:
    album = MusicBrainzClient(http).details(OK_COMPUTER)

    assert album is not None
    assert album.title == "OK Computer"
    assert album.external_ids == {SOURCE: OK_COMPUTER, "wikidata": "Q202996"}
    # The usual 12-track edition, not the 15 / 27 / 33-track bonus and deluxe ones.
    assert (album.details["tracks"], album.details["runtime"]) == (12, 53)
    assert album.length_hours == pytest.approx(53 / 60)
    assert album.details["genres"][:2] == ["alternative rock", "art rock"]  # the album's own
    lookup, browse = (r.url.params for r in mb_site.requests)
    assert lookup["inc"] == "artist-credits+url-rels+genres"
    assert (browse["status"], browse["inc"]) == ("official", "media+recordings")
    assert browse["limit"] == "100"


def test_details_refuse_a_malformed_id_without_a_request(mb_site: Any, http: HttpClient) -> None:
    assert MusicBrainzClient(http).details("../release/1") is None
    assert mb_site.requests == []


def test_details_of_an_unknown_release_group_are_none(mb_site: Any, http: HttpClient) -> None:
    assert MusicBrainzClient(http).details("00000000-0000-0000-0000-000000000000") is None


def test_a_failing_search_is_a_source_error_without_the_url(site: Any, http: HttpClient) -> None:
    site.route(lambda r: httpx.Response(400, text="bad"))
    with pytest.raises(SourceError) as raised:
        MusicBrainzClient(http).search("OK Computer")
    assert "musicbrainz.org" not in str(raised.value)


def test_search_drops_singles_and_keeps_the_limit(site: Any, http: HttpClient) -> None:
    # Global observation 3: "thank u, next" the single cluttered the album search.
    def group(n: int, kind: str | None) -> dict[str, Any]:
        return {
            "id": f"00000000-0000-0000-0000-00000000000{n}",
            "title": f"T{n}",
            "primary-type": kind,
        }

    groups = [
        group(1, "Single"),
        group(2, "Album"),
        group(3, "EP"),
        group(4, None),
        group(5, "single"),
        group(6, "Album"),
    ]
    site.route(lambda r: httpx.Response(200, json={"release-groups": groups}))
    found = MusicBrainzClient(http).search("thank u, next", limit=3)

    assert [c.title for c in found] == ["T2", "T3", "T4"]


def test_artist_credit_keeps_join_phrases_and_artist_names() -> None:
    credit = [
        {"name": "Simon", "joinphrase": " & ", "artist": {"name": "Paul Simon"}},
        {"name": "Garfunkel", "joinphrase": "", "artist": {"name": "Art Garfunkel"}},
    ]
    assert artist_credit(credit) == "Simon & Garfunkel"
    assert artist_names(credit) == ["Paul Simon", "Art Garfunkel"]


def release(day: str | None, *lengths: int | None) -> dict[str, Any]:
    return {"date": day, "media": [{"tracks": [{"length": n} for n in lengths]}]}


def test_representative_tracks_prefer_the_common_edition_then_a_timed_one() -> None:
    assert representative_tracks([]) == (None, None)
    releases = [
        release("1990", 60_000, 60_000, 60_000),  # a bonus-track edition
        release("1991", 60_000, None),  # the common count, but one track untimed
        release("1992", 90_000, 90_000),
        release(None, 60_000, 60_000),
    ]
    assert representative_tracks(releases) == (2, 3)
    assert representative_tracks([release("1990", None, None)]) == (2, None)


def test_cover_art_archive_reads_the_musicbrainz_id(mb_site: Any) -> None:
    client = CoverArtArchiveClient()

    assert id_source(client) == SOURCE
    assert client.search("OK Computer") == []
    found = client.details(OK_COMPUTER)
    assert found is not None
    assert [(c.url, c.source, c.kind) for c in found.covers] == [
        (f"{CAA}/{OK_COMPUTER}/front-1200", "coverartarchive", "front")
    ]
    assert client.details("not-an-mbid") is None
    assert mb_site.requests == []  # no request: the URL is built from the ID


def test_album_sources_and_registry(http: HttpClient) -> None:
    assert [s.name for s in album_match_sources(http, NO_KEYS)] == [SOURCE, "wikidata"]
    assert [s.name for s in registry.all_sources(Medium.ALBUM, http, NO_KEYS)] == [
        SOURCE,
        "wikidata",
    ]
    assert registry.length_source(Medium.ALBUM, http) is None
    keys = ApiKeys(rawg="", tmdb="", steam="", discogs="")
    albums = registry.cover_only_sources(Medium.ALBUM, http, keys)
    assert [s.name for s in albums] == ["coverartarchive"]
    assert registry.cover_only_sources(Medium.FILM, http, keys) == []


def test_musicbrainz_and_wikidata_hits_merge_with_the_artist() -> None:
    mb = WorkCandidate(
        source=SOURCE,
        source_id=OK_COMPUTER,
        title="OK Computer",
        external_ids={SOURCE: OK_COMPUTER},
        details={"artists": ["Radiohead"]},
    )
    wikidata = WorkCandidate(
        source="wikidata",
        source_id="Q202996",
        title="OK Computer",
        polish_title="OK Computer",
        external_ids={"wikidata": "Q202996", SOURCE: OK_COMPUTER},
    )
    [hit] = merge_candidates([[mb], [wikidata]], "artists")
    assert hit.sources == (SOURCE, "wikidata")
    assert hit.creators == ("Radiohead",)
