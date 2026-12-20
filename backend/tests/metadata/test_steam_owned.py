"""The Steam Web API owned-games client against a recorded-format response (no network)."""

from pathlib import Path
from typing import Any

import httpx
import pytest

from mediary.metadata.http import HttpClient
from mediary.metadata.steam_owned import (
    NO_ID,
    NO_KEY,
    PRIVATE,
    OwnedGame,
    SteamOwnedClient,
    parse_owned_games,
)
from mediary.metadata.types import SourceError

KEY = "SECRETKEY123"
STEAM_ID = "12345678901234567"  # obviously fake (17 digits)


def is_owned_games(request: httpx.Request) -> bool:
    return request.url.path == "/IPlayerService/GetOwnedGames/v1/"


def test_owned_games_are_parsed_with_playtime(site: Any, http: HttpClient) -> None:
    site.json(is_owned_games, "steam/owned_games.json")

    games = SteamOwnedClient(http, KEY, STEAM_ID).owned_games()

    assert games[:2] == [
        OwnedGame(app_id="753640", name="Outer Wilds", playtime_minutes=1830),
        OwnedGame(app_id="1145360", name="Hades", playtime_minutes=3121),
    ]
    assert len(games) == 4
    params = site.requests[0].url.params
    assert (params["steamid"], params["include_appinfo"], params["key"]) == (STEAM_ID, "1", KEY)
    assert site.requests[0].url.host == "api.steampowered.com"


def test_every_run_asks_steam_again_and_nothing_reaches_disk(
    site: Any, http: HttpClient, tmp_path: Path
) -> None:
    site.json(is_owned_games, "steam/owned_games.json")
    client = SteamOwnedClient(http, KEY, STEAM_ID)

    client.owned_games()
    client.owned_games()

    assert len(site.requests) == 2
    # The owned-games list is personal and never read back: it is not cached at all.
    assert not list((tmp_path / "cache").rglob("*.json"))


def test_a_private_profile_says_what_to_change(site: Any, http: HttpClient) -> None:
    site.json(is_owned_games, {"response": {}})

    with pytest.raises(SourceError, match="Game details"):
        SteamOwnedClient(http, KEY, STEAM_ID).owned_games()


def test_http_errors_never_show_the_key(site: Any, http: HttpClient) -> None:
    site.route(lambda request: httpx.Response(403) if is_owned_games(request) else None)

    with pytest.raises(SourceError) as error:
        SteamOwnedClient(http, KEY, STEAM_ID).owned_games()

    assert "HTTP 403" in str(error.value)
    assert KEY not in str(error.value)
    # Raised without its cause: a printed traceback never shows httpx's URL (with the key).
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__


@pytest.mark.parametrize(
    ("key", "steam_id", "reason"),
    [("", STEAM_ID, NO_KEY), (KEY, "", NO_ID), (KEY, "my-vanity-name", NO_ID)],
)
def test_missing_config_fails_without_a_request(
    site: Any, http: HttpClient, key: str, steam_id: str, reason: str
) -> None:
    client = SteamOwnedClient(http, key, steam_id)

    assert client.disabled_reason == reason
    with pytest.raises(SourceError, match=r"config\.local\.toml"):
        client.owned_games()
    assert site.requests == []


def test_games_without_a_name_or_playtime_still_parse() -> None:
    games = parse_owned_games({"response": {"game_count": 1, "games": [{"appid": 10}]}})

    assert games == [OwnedGame(app_id="10", name="Steam app 10", playtime_minutes=0)]
    assert PRIVATE.startswith("Steam returned no games")
