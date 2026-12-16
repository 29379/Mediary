from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

from mediary.library.enums import DatePrecision
from mediary.metadata.http import HttpClient
from mediary.metadata.rawg import RawgClient
from mediary.metadata.types import SourceError

KEY = "secret-rawg-key"


@pytest.fixture
def rawg_site(site: Any) -> Any:
    site.json(lambda r: r.url.path == "/api/games", "rawg/search_outer_wilds.json")
    site.json(lambda r: r.url.path == "/api/games/outer-wilds", "rawg/game_outer_wilds.json")
    site.json(
        lambda r: r.url.path == "/api/games/outer-wilds/screenshots",
        "rawg/screenshots_outer_wilds.json",
    )
    site.route(lambda r: httpx.Response(404, json={"detail": "Not found."}))
    return site


def test_disabled_without_a_key(rawg_site: Any, http: HttpClient) -> None:
    client = RawgClient(http, "  ")

    assert client.disabled_reason is not None
    assert "RAWG key" in client.disabled_reason
    assert client.search("Outer Wilds") == []
    assert client.details("outer-wilds") is None
    assert rawg_site.requests == []


def test_enabled_with_a_key(http: HttpClient) -> None:
    assert RawgClient(http, KEY).disabled_reason is None


def test_search_parses_results(rawg_site: Any, http: HttpClient) -> None:
    found = RawgClient(http, KEY).search("Outer Wilds")

    assert [c.source_id for c in found] == ["outer-wilds", "outer-wilds-2"]
    game, sequel = found
    assert (game.release_date, game.release_precision) == (date(2019, 5, 28), DatePrecision.DAY)
    assert game.external_ids == {"rawg": "outer-wilds"}
    assert game.details["platforms"] == ["PC", "Nintendo Switch"]
    # The background is not repeated as a screenshot; screenshots are capped at 3.
    assert [(c.kind, c.url.rsplit("/", 1)[1]) for c in game.covers] == [
        ("background", "outer-wilds-bg.jpg"),
        ("screenshot", "ow-1.jpg"),
        ("screenshot", "ow-2.jpg"),
        ("screenshot", "ow-3.jpg"),
    ]
    # "To be announced" → unknown date, no covers.
    assert (sequel.release_date, sequel.year, sequel.covers) == (None, None, ())
    params = rawg_site.requests[0].url.params
    assert (params["search"], params["page_size"], params["key"]) == ("Outer Wilds", "5", KEY)


def test_details_add_screenshots_and_companies(rawg_site: Any, http: HttpClient) -> None:
    game = RawgClient(http, KEY).details("outer-wilds")

    assert game is not None
    assert game.title == "Outer Wilds" and game.aliases == ()
    assert game.details["developers"] == ["Mobius Digital"]
    assert game.details["publishers"] == ["Annapurna Interactive"]
    assert [c.url.rsplit("/", 1)[1] for c in game.covers] == [
        "outer-wilds-bg.jpg",
        "ow-extra.jpg",
        "ow-1.jpg",
        "ow-2.jpg",
    ]


def test_unknown_game_is_none(rawg_site: Any, http: HttpClient) -> None:
    assert RawgClient(http, KEY).details("no-such-game") is None


def test_errors_never_show_the_key(site: Any, http: HttpClient) -> None:
    site.route(lambda _: httpx.Response(401))
    with pytest.raises(SourceError) as error:
        RawgClient(http, KEY).search("Outer Wilds")
    assert KEY not in str(error.value)
    assert str(error.value) == "rawg: HTTP 401"


def test_the_key_never_reaches_the_cache(rawg_site: Any, http: HttpClient, tmp_path: Path) -> None:
    RawgClient(http, KEY).search("Outer Wilds")
    RawgClient(http, KEY).details("outer-wilds")

    files = list((tmp_path / "cache").rglob("*.json"))
    assert len(files) == 3
    assert all(KEY not in path.read_text("utf-8") for path in files)
