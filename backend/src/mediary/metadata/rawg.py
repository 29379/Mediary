"""RAWG client: search + details (key from data/config.local.toml). RAWG's terms require a
credit link wherever its data is shown. Without a key the client is disabled."""

from typing import Any

from mediary.metadata.dates import parse_iso
from mediary.metadata.http import HttpClient, Params, fetch_json
from mediary.metadata.settings import RawgSettings, load_metadata_settings
from mediary.metadata.types import CoverCandidate, WorkCandidate

SOURCE = "rawg"
NO_KEY = "no RAWG key in data/config.local.toml ([keys] rawg)"


class RawgClient:
    name = SOURCE

    def __init__(self, http: HttpClient, key: str, settings: RawgSettings | None = None) -> None:
        self._http = http
        self._key = key.strip()
        self._settings = settings or load_metadata_settings().rawg

    @property
    def disabled_reason(self) -> str | None:
        return None if self._key else NO_KEY

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        if not self._key:
            return []
        params: Params = {"key": self._key, "search": query, "page_size": limit}
        data = fetch_json(self._http, SOURCE, f"{self._settings.base_url}/games", params)
        return [parse_game(game, self._settings) for game in data.get("results", [])[:limit]]

    def details(self, source_id: str) -> WorkCandidate | None:
        """`source_id` is the RAWG slug (the form Wikidata P9968 stores) or the numeric id."""
        if not self._key:
            return None
        url = f"{self._settings.base_url}/games/{source_id}"
        game = fetch_json(self._http, SOURCE, url, {"key": self._key}, missing_ok=True)
        if not game:
            return None
        shots = fetch_json(self._http, SOURCE, f"{url}/screenshots", {"key": self._key})
        return parse_game(game, self._settings, (shots or {}).get("results", []))


def parse_game(
    game: dict[str, Any], settings: RawgSettings, screenshots: list[dict[str, Any]] | None = None
) -> WorkCandidate:
    """A search result or a details payload (+ its screenshots) → a candidate."""
    released, precision = parse_iso(None if game.get("tba") else game.get("released"))
    slug = str(game.get("slug") or game["id"])
    title = (game.get("name") or "").strip()
    original = (game.get("name_original") or "").strip()
    return WorkCandidate(
        source=SOURCE,
        source_id=slug,
        title=title,
        aliases=(original,) if original and original != title else (),
        release_date=released,
        release_precision=precision,
        external_ids={SOURCE: slug},
        covers=_covers(game, screenshots, settings),
        details={
            "rawg_id": game.get("id"),
            "tba": bool(game.get("tba")),
            "developers": _names(game.get("developers")),
            "publishers": _names(game.get("publishers")),
            "genres": _names(game.get("genres")),
            "platforms": [item["platform"]["name"] for item in game.get("platforms") or []],
        },
    )


def _names(items: list[dict[str, Any]] | None) -> list[str]:
    return [item["name"] for item in items or []]


def _covers(
    game: dict[str, Any], screenshots: list[dict[str, Any]] | None, settings: RawgSettings
) -> tuple[CoverCandidate, ...]:
    backgrounds = [
        url
        for url in (game.get("background_image"), game.get("background_image_additional"))
        if url
    ]
    # Search results repeat the background as their first "short screenshot".
    shots = screenshots if screenshots is not None else game.get("short_screenshots") or []
    shot_urls = list(dict.fromkeys(s["image"] for s in shots if s["image"] not in backgrounds))
    return tuple(
        [CoverCandidate(url, SOURCE, "background") for url in dict.fromkeys(backgrounds)]
        + [
            CoverCandidate(url, SOURCE, "screenshot")
            for url in shot_urls[: settings.max_screenshots]
        ]
    )
