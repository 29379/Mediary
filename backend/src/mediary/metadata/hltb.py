"""HowLongToBeat client via `howlongtobeatpy` (scraping, fragile; README §13).

The library makes its own requests, so this wrapper gives it Mediary's User-Agent, takes a
token from the shared rate limiter per call and caches the parsed results through the shared
JSON cache. Any failure is logged and yields no result: a missing length is never an error.
"""

import logging
from collections.abc import Callable
from datetime import date
from typing import Any, Protocol
from urllib.parse import quote

from mediary.library.enums import DatePrecision
from mediary.metadata.http import HttpClient, load_sources_settings, user_agent
from mediary.metadata.settings import HltbSettings, load_metadata_settings
from mediary.metadata.types import WorkCandidate

SOURCE = "hltb"
FIELDS = ("game_id", "game_name", "game_alias", "game_type", "release_world", "main_story")

# HLTB names sometimes carry invisible characters (e.g. a leading zero-width space).
INVISIBLE = "\u200b\u200c\u200d\ufeff"

log = logging.getLogger(__name__)


class HltbBackend(Protocol):
    """The part of `howlongtobeatpy.HowLongToBeat` this client uses."""

    def search(self, game_name: str) -> list[Any] | None: ...

    def search_from_id(self, game_id: int) -> Any: ...


def default_backend(minimum_similarity: float) -> HltbBackend:
    from howlongtobeatpy import HowLongToBeat
    from howlongtobeatpy.HTMLRequests import HTMLRequests

    # The library's own (honest) User-Agent is replaced by Mediary's (README §1.5).
    HTMLRequests.USER_AGENT = user_agent(load_sources_settings().client.contact_url)
    backend: HltbBackend = HowLongToBeat(minimum_similarity)
    return backend


class _NoResultError(Exception):
    """The backend returned nothing usable; raised so the failure is not cached."""


class HltbClient:
    name = SOURCE

    def __init__(
        self,
        http: HttpClient,
        settings: HltbSettings | None = None,
        backend: HltbBackend | None = None,
    ) -> None:
        self._http = http
        self._settings = settings or load_metadata_settings().hltb
        self._backend = backend

    @property
    def disabled_reason(self) -> str | None:
        return None

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        """Candidates by similarity (the library's order); [] on any failure."""
        rows = self._cached(f"search?q={quote(query)}", lambda backend: backend.search(query))
        return [parse_entry(row) for row in (rows or [])[:limit]]

    def details(self, source_id: str) -> WorkCandidate | None:
        if not source_id.isdigit():
            return None
        rows = self._cached(
            f"game?id={source_id}", lambda backend: [backend.search_from_id(int(source_id))]
        )
        return parse_entry(rows[0]) if rows else None

    def main_story_hours(self, query: str) -> float | None:
        """The best hit's main-story hours, or None (not found, no time, or a failure)."""
        found = self.search(query, limit=1)
        return found[0].length_hours if found else None

    def _cached(
        self, path: str, call: Callable[[HltbBackend], list[Any] | None]
    ) -> list[dict[str, Any]] | None:
        def produce() -> list[dict[str, Any]]:
            for _ in range(self._settings.tokens_per_search):
                self._http.throttle(self._settings.host)
            entries = call(self._get_backend())
            if entries is None or None in entries:
                raise _NoResultError
            return [{name: getattr(entry, name, None) for name in FIELDS} for entry in entries]

        try:
            url = f"https://{self._settings.host}/mediary/{path}"
            rows: list[dict[str, Any]] = self._http.cached_json(url, produce).data
        except _NoResultError:
            log.warning("HLTB returned nothing for %s", path)
            return None
        except Exception:  # scraping breaks in many ways; a length is never worth a crash
            log.warning("HLTB lookup failed for %s", path, exc_info=True)
            return None
        return rows

    def _get_backend(self) -> HltbBackend:
        if self._backend is None:
            self._backend = default_backend(self._settings.minimum_similarity)
        return self._backend


def parse_entry(row: dict[str, Any]) -> WorkCandidate:
    game_id = str(row["game_id"])
    year = row.get("release_world")
    known_year = isinstance(year, int) and year > 0
    released = date(year, 1, 1) if isinstance(year, int) and known_year else None
    hours = row.get("main_story")
    alias = _clean(row.get("game_alias"))
    return WorkCandidate(
        source=SOURCE,
        source_id=game_id,
        title=_clean(row.get("game_name")),
        aliases=tuple(_clean(part) for part in alias.split(",") if _clean(part)),
        release_date=released,
        release_precision=DatePrecision.YEAR if known_year else DatePrecision.UNKNOWN,
        external_ids={SOURCE: game_id},
        length_hours=float(hours) if hours else None,
        details={"kind": row.get("game_type")},
    )


def _clean(text: str | None) -> str:
    return (text or "").strip().strip(INVISIBLE).strip()
