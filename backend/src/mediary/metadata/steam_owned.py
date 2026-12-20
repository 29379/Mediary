"""Steam Web API client for the owned-games import: `IPlayerService/GetOwnedGames`.

Needs the Steam key (`[keys] steam`) and the user's SteamID64 (`[accounts] steam_id`) from
data/config.local.toml, and a profile whose game details are public. The list is fetched
fresh on every run and never cached (it changes, and it is personal); the key is never part of
an error message.
"""

import re
from dataclasses import dataclass
from typing import Any

from mediary.metadata.http import HttpClient, Params, fetch_json
from mediary.metadata.settings import SteamSettings, load_metadata_settings
from mediary.metadata.types import SourceError

SOURCE = "steam"
STEAM_ID = re.compile(r"\d{17}")
NO_KEY = "no Steam Web API key in data/config.local.toml ([keys] steam)"
NO_ID = "no SteamID64 in data/config.local.toml ([accounts] steam_id, 17 digits)"
PRIVATE = (
    "Steam returned no games: set the profile's 'Game details' to Public "
    "(Steam → Edit Profile → Privacy Settings)"
)


@dataclass(frozen=True)
class OwnedGame:
    app_id: str
    name: str
    playtime_minutes: int  # all-time playtime on Steam; 0 = never played


def parse_owned_games(data: Any) -> list[OwnedGame]:
    """The `GetOwnedGames` body → games. A private profile answers `{"response": {}}`."""
    response = (data or {}).get("response") or {}
    if "games" not in response:
        raise SourceError(SOURCE, PRIVATE)
    return [
        OwnedGame(
            app_id=str(game["appid"]),
            name=str(game.get("name") or f"Steam app {game['appid']}").strip(),
            playtime_minutes=int(game.get("playtime_forever") or 0),
        )
        for game in response["games"]
    ]


class SteamOwnedClient:
    def __init__(
        self, http: HttpClient, key: str, steam_id: str, settings: SteamSettings | None = None
    ) -> None:
        self._http = http
        self._key = key.strip()
        self._steam_id = steam_id.strip()
        self._settings = settings or load_metadata_settings().steam

    @property
    def disabled_reason(self) -> str | None:
        if not self._key:
            return NO_KEY
        if not STEAM_ID.fullmatch(self._steam_id):
            return NO_ID
        return None

    def owned_games(self) -> list[OwnedGame]:
        """Every game the account owns, with its playtime. Raises `SourceError`."""
        reason = self.disabled_reason
        if reason:
            raise SourceError(SOURCE, reason)
        params: Params = {
            "key": self._key,
            "steamid": self._steam_id,
            "include_appinfo": 1,
            "format": "json",
        }
        data = fetch_json(self._http, SOURCE, self._settings.owned_games_url, params, store=False)
        return parse_owned_games(data)
