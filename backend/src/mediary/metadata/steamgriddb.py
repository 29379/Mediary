"""SteamGridDB client (key: `[keys] steam_grid_db`, sent as a Bearer header; stage 46, ADR-0021).

A cover-only SOURCE for games (`registry.MediumSources.covers`), asked after Steam and before
RAWG: its grids are cover-style art, unlike RAWG's in-game backgrounds. A WORK has no
SteamGridDB ID at first, so the cover pipeline calls `resolve` once: an autocomplete search
whose single hit with the exact normalised title and the year (± the matcher's tolerance) gives
the ID, which the pipeline stores as `steamgriddb`. Without a key the client is disabled.
"""

from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import quote

from mediary.imports.matching import LocalWork, is_exact, load_match_settings
from mediary.library.enums import DatePrecision
from mediary.metadata.http import HttpClient, fetch_json
from mediary.metadata.settings import SteamGridDbSettings, load_metadata_settings
from mediary.metadata.types import CoverCandidate, WorkCandidate
from mediary.security.ids import is_valid_id

SOURCE = "steamgriddb"
NO_KEY = "no SteamGridDB key in data/config.local.toml ([keys] steam_grid_db)"


class SteamGridDbClient:
    name = SOURCE

    def __init__(
        self, http: HttpClient, key: str, settings: SteamGridDbSettings | None = None
    ) -> None:
        self._http = http
        self._key = key.strip()
        self._settings = settings or load_metadata_settings().steamgriddb

    @property
    def disabled_reason(self) -> str | None:
        return None if self._key else NO_KEY

    def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        headers = {"Authorization": f"Bearer {self._key}"}
        url = f"{self._settings.base_url}{path}"
        return fetch_json(self._http, SOURCE, url, params, missing_ok=True, headers=headers)

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        """Autocomplete hits (title + release date only; no images)."""
        if not self._key or not query.strip():
            return []
        data = self._get(f"/search/autocomplete/{quote(query.strip(), safe='')}")
        hits = (data or {}).get("data") or []
        return [parse_game(hit) for hit in hits[:limit] if is_valid_id(SOURCE, str(hit.get("id")))]

    def resolve(self, title: str, year: int | None, polish_title: str | None = None) -> str | None:
        """The SteamGridDB id of the one hit with the exact normalised title and the year
        (± `year_tolerance`); None with no year, no such hit or several."""
        if year is None:
            return None
        settings = load_match_settings()
        local = LocalWork(title, year, polish_title, {})
        hits = [hit for hit in self.search(title, 10) if is_exact(local, hit, settings)]
        return hits[0].source_id if len(hits) == 1 else None

    def details(self, source_id: str) -> WorkCandidate | None:
        """The game's grids as cover candidates, shape by shape (settings order), best score
        first within a shape; static, no NSFW / humor / epilepsy images."""
        if not self._key or not is_valid_id(SOURCE, source_id):
            return None
        settings = self._settings
        params = {
            "dimensions": ",".join(d for shape in settings.shapes for d in shape.dimensions),
            "mimes": ",".join(settings.mimes),
            "types": "static",
            "nsfw": "false",
            "humor": "false",
            "epilepsy": "false",
        }
        data = self._get(f"/grids/game/{source_id}", params)
        grids = (data or {}).get("data") or []
        return WorkCandidate(
            source=SOURCE,
            source_id=source_id,
            title="",
            external_ids={SOURCE: source_id},
            covers=grid_covers(grids, settings),
        )


def parse_game(hit: dict[str, Any]) -> WorkCandidate:
    released = _date(hit.get("release_date"))
    return WorkCandidate(
        source=SOURCE,
        source_id=str(hit["id"]),
        title=str(hit.get("name", "")).strip(),
        release_date=released,
        release_precision=DatePrecision.DAY if released else DatePrecision.UNKNOWN,
        external_ids={SOURCE: str(hit["id"])},
    )


def grid_covers(
    grids: list[dict[str, Any]], settings: SteamGridDbSettings
) -> tuple[CoverCandidate, ...]:
    """Grids → candidates in shape order, then by score (the API's order breaks ties)."""
    shape_of = {
        dim: (rank, shape.kind)
        for rank, shape in enumerate(settings.shapes)
        for dim in shape.dimensions
    }
    ranked: list[tuple[int, int, int, CoverCandidate]] = []
    for index, grid in enumerate(grids):
        size = f"{grid.get('width')}x{grid.get('height')}"
        url = grid.get("url")
        if size not in shape_of or not isinstance(url, str):
            continue
        rank, kind = shape_of[size]
        candidate = CoverCandidate(url, SOURCE, kind, grid.get("width"), grid.get("height"))
        ranked.append((rank, -int(grid.get("score") or 0), index, candidate))
    ranked.sort(key=lambda item: item[:3])
    return tuple(item[3] for item in ranked[: settings.max_images])


def _date(value: Any) -> date | None:
    """SteamGridDB release dates are Unix timestamps (UTC)."""
    if not isinstance(value, int | float) or value <= 0:
        return None
    return datetime.fromtimestamp(value, UTC).date()
