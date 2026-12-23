"""Steam store client: store search + `appdetails` (no key). Rate: sources.toml."""

from typing import Any

from mediary.metadata.dates import parse_english
from mediary.metadata.http import HttpClient, fetch_json
from mediary.metadata.settings import SteamSettings, load_metadata_settings
from mediary.metadata.types import CoverCandidate, WorkCandidate

SOURCE = "steam"
HEADER_SIZE = (460, 215)


class SteamClient:
    name = SOURCE

    def __init__(self, http: HttpClient, settings: SteamSettings | None = None) -> None:
        self._http = http
        self._settings = settings or load_metadata_settings().steam

    @property
    def disabled_reason(self) -> str | None:
        return None

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        """Store search hits, each completed with its `appdetails` (one request per hit)."""
        settings = self._settings
        params = {"term": query, "l": settings.language, "cc": settings.country}
        data = fetch_json(self._http, SOURCE, settings.search_url, params)
        app_ids = [str(item["id"]) for item in data.get("items", []) if item.get("type") == "app"]
        candidates = (self.details(app_id) for app_id in app_ids[:limit])
        return [candidate for candidate in candidates if candidate is not None]

    def details(self, source_id: str) -> WorkCandidate | None:
        settings = self._settings
        params = {"appids": source_id, "l": settings.language}
        data = fetch_json(self._http, SOURCE, settings.details_url, params)
        entry = (data or {}).get(source_id) or {}
        if not entry.get("success"):
            return None
        return parse_app(source_id, entry["data"], settings)


def parse_app(app_id: str, app: dict[str, Any], settings: SteamSettings) -> WorkCandidate | None:
    """One `appdetails` payload → a candidate; None for types outside `settings.types`."""
    kind = app.get("type")
    if kind not in settings.types:
        return None
    release = app.get("release_date") or {}
    released, precision = parse_english(release.get("date"))
    return WorkCandidate(
        source=SOURCE,
        source_id=app_id,
        title=app.get("name", "").strip(),
        release_date=released,
        release_precision=precision,
        external_ids={SOURCE: app_id},
        covers=_covers(app_id, app, settings),
        details={
            "kind": kind,
            "coming_soon": bool(release.get("coming_soon")),
            "developers": app.get("developers", []),
            "publishers": app.get("publishers", []),
            "genres": [genre["description"] for genre in app.get("genres", [])],
            "description": _text(app.get("short_description")),
            "platforms": [name for name, on in (app.get("platforms") or {}).items() if on],
        },
    )


def _covers(
    app_id: str, app: dict[str, Any], settings: SteamSettings
) -> tuple[CoverCandidate, ...]:
    header = (
        [CoverCandidate(app["header_image"], SOURCE, "header", *HEADER_SIZE)]
        if app.get("header_image")
        else []
    )
    built = [
        CoverCandidate(
            image.url.format(appid=app_id), SOURCE, image.kind, image.width, image.height
        )
        for image in settings.images
    ]
    rank = {kind: index for index, kind in enumerate(settings.order)}
    covers = sorted(header + built, key=lambda cover: rank.get(cover.kind, len(rank)))
    screenshots = app.get("screenshots", [])[: settings.max_screenshots]
    covers.extend(CoverCandidate(shot["path_full"], SOURCE, "screenshot") for shot in screenshots)
    return tuple(covers)


def _text(value: Any) -> str | None:
    """A plain-text field as given (Steam's short description), or None when empty."""
    return value.strip() or None if isinstance(value, str) else None
