"""SteamGridDB client (stage 46): key in a header, exact title + year resolve, grid order."""

from datetime import date
from typing import Any

import httpx
import pytest

from mediary.metadata.http import HttpClient
from mediary.metadata.steamgriddb import SteamGridDbClient

KEY = "secret-sgdb-key"


@pytest.fixture
def sgdb_site(site: Any) -> Any:
    site.json(
        lambda r: r.url.path.startswith("/api/v2/search/autocomplete/"),
        "steamgriddb/search_most_wanted.json",
    )
    site.json(
        lambda r: r.url.path == "/api/v2/grids/game/5258915", "steamgriddb/grids_5258915.json"
    )
    site.route(lambda r: httpx.Response(404, json={"success": False, "errors": ["Not found"]}))
    return site


def test_disabled_without_a_key(sgdb_site: Any, http: HttpClient) -> None:
    client = SteamGridDbClient(http, " ")

    assert client.disabled_reason is not None
    assert "steam_grid_db" in client.disabled_reason
    assert client.search("Need for Speed") == []
    assert client.details("5258915") is None
    assert sgdb_site.requests == []


def test_the_key_goes_in_a_header_not_the_url(sgdb_site: Any, http: HttpClient) -> None:
    SteamGridDbClient(http, KEY).search("Need for Speed: Most Wanted")

    request = sgdb_site.requests[0]
    assert request.headers["Authorization"] == f"Bearer {KEY}"
    assert KEY not in str(request.url)
    assert request.url.raw_path.decode().startswith(
        "/api/v2/search/autocomplete/Need%20for%20Speed%3A"
    )


def test_search_parses_unix_release_dates(sgdb_site: Any, http: HttpClient) -> None:
    hits = SteamGridDbClient(http, KEY).search("Need for Speed: Most Wanted")

    assert [hit.source_id for hit in hits][:2] == ["38250", "5258915"]
    assert hits[1].release_date == date(2005, 11, 11)
    assert hits[1].external_ids == {"steamgriddb": "5258915"}
    assert hits[4].release_date is None  # no date in the hit


@pytest.mark.parametrize(
    ("title", "year", "expected"),
    [
        ("Need for Speed: Most Wanted", 2005, "5258915"),  # the 2005 game, not the 2012 one
        ("need for speed most wanted", 2006, "5258915"),  # normalised title, year ± 1
        ("Need for Speed: Most Wanted", 2012, "38250"),
        ("Need for Speed: Most Wanted", 2009, None),  # no hit in the year
        ("Need for Speed: Most Wanted", None, None),  # no year: never guessed
        ("Need for Speed", 2005, None),  # no exact title
    ],
)
def test_resolve_needs_one_exact_title_and_year(
    sgdb_site: Any, http: HttpClient, title: str, year: int | None, expected: str | None
) -> None:
    assert SteamGridDbClient(http, KEY).resolve(title, year) == expected


def test_resolve_skips_two_exact_hits(site: Any, http: HttpClient) -> None:
    twins = {
        "success": True,
        "data": [
            {"id": 1, "name": "Doom", "release_date": 1131667200},
            {"id": 2, "name": "DOOM", "release_date": 1131667200},
        ],
    }
    site.json(lambda r: True, twins)

    assert SteamGridDbClient(http, KEY).resolve("Doom", 2005) is None


def test_grids_go_landscape_square_portrait_best_score_first(
    sgdb_site: Any, http: HttpClient
) -> None:
    found = SteamGridDbClient(http, KEY).details("5258915")

    assert found is not None
    assert [(c.kind, c.url.rsplit("/", 1)[1]) for c in found.covers] == [
        ("grid_landscape", "landscape-best.png"),
        ("grid_landscape", "landscape-small.png"),
        ("grid_square", "square.png"),
        ("grid_portrait", "portrait-a.png"),  # max_images = 4; an unknown size is dropped
    ]
    params = sgdb_site.requests[0].url.params
    assert params["types"] == "static"
    assert (params["nsfw"], params["humor"], params["epilepsy"]) == ("false", "false", "false")
    assert "920x430" in params["dimensions"] and "600x900" in params["dimensions"]


def test_bad_ids_are_never_sent(sgdb_site: Any, http: HttpClient) -> None:
    assert SteamGridDbClient(http, KEY).details("../etc") is None
    assert sgdb_site.requests == []


def test_a_game_without_grids_has_no_covers(sgdb_site: Any, http: HttpClient) -> None:
    found = SteamGridDbClient(http, KEY).details("12345")

    assert found is None or found.covers == ()
