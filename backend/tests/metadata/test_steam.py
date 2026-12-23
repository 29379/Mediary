from datetime import date
from typing import Any

import httpx
import pytest

from mediary.library.enums import DatePrecision
from mediary.metadata.http import HttpClient
from mediary.metadata.steam import SteamClient
from mediary.metadata.types import SourceError


def is_search(request: httpx.Request) -> bool:
    return request.url.path == "/api/storesearch/"


def appdetails(app_id: str):  # type: ignore[no-untyped-def]
    return lambda request: request.url.params.get("appids") == app_id


@pytest.fixture
def steam_site(site: Any) -> Any:
    site.json(is_search, "steam/storesearch_outer_wilds.json")
    for app_id in ("753640", "1622100", "1286760"):
        site.json(appdetails(app_id), f"steam/appdetails_{app_id}.json")
    return site


def test_search_completes_hits_and_drops_non_games(steam_site: Any, http: HttpClient) -> None:
    found = SteamClient(http).search("Outer Wilds")

    # The soundtrack (type "music") is not a candidate; the DLC is.
    assert [(c.title, c.details["kind"]) for c in found] == [
        ("Outer Wilds", "game"),
        ("Outer Wilds - Echoes of the Eye", "dlc"),
    ]
    search = steam_site.requests[0]
    assert search.url.params["term"] == "Outer Wilds"
    assert search.url.params["l"] == "english"


def test_search_respects_the_limit(steam_site: Any, http: HttpClient) -> None:
    assert len(SteamClient(http).search("Outer Wilds", limit=1)) == 1
    assert len(steam_site.requests) == 2  # one search + one appdetails


def test_details_parse_the_common_shape(steam_site: Any, http: HttpClient) -> None:
    game = SteamClient(http).details("753640")

    assert game is not None
    assert (game.source, game.source_id, game.title) == ("steam", "753640", "Outer Wilds")
    assert (game.release_date, game.release_precision) == (date(2020, 6, 18), DatePrecision.DAY)
    assert game.year == 2020
    assert game.external_ids == {"steam": "753640"}
    assert game.length_hours is None
    assert game.details["developers"] == ["Mobius Digital"]
    assert game.details["platforms"] == ["windows"]
    # Round 4 (K.3): the capsule (with the title) first, the logo-less hero after the header.
    assert [c.kind for c in game.covers] == [
        "capsule",
        "header",
        "hero",
        "screenshot",
        "screenshot",
        "screenshot",
    ]
    capsule, header, hero = game.covers[:3]
    assert "/753640/" in header.url and (header.width, header.height) == (460, 215)
    assert capsule.url.endswith("/apps/753640/capsule_616x353.jpg")
    assert hero.url.endswith("/apps/753640/library_hero.jpg")
    assert all(c.source == "steam" for c in game.covers)


def test_unsuccessful_appdetails_is_none(site: Any, http: HttpClient) -> None:
    site.json(appdetails("1"), {"1": {"success": False}})
    assert SteamClient(http).details("1") is None


def test_http_failure_is_a_source_error(site: Any, http: HttpClient) -> None:
    site.route(lambda _: httpx.Response(500))
    with pytest.raises(SourceError, match="steam: HTTP 500"):
        SteamClient(http).search("Outer Wilds")


def test_responses_are_cached(steam_site: Any, http: HttpClient) -> None:
    SteamClient(http).details("753640")
    SteamClient(http).details("753640")
    assert len(steam_site.requests) == 1
