"""Open Library client (no key; 3 req/s with the identifying User-Agent, sources.toml). A book
WORK is an Open Library **work** (every edition and translation is one of its editions).

The SOURCE name is `openlibrary`, the name Wikidata (P648), the link template and the ID
pattern use too; the external ID is the work OLID ("OL27482W"). A search is one request to
`search.json`; `details` reads the work record and the work's search-index row (author names,
first publish year, the median page count of its editions). Covers are built from CoverIDs
only (`covers.openlibrary.org/b/id/...`), never from an ISBN: ISBN lookups are rate-capped and
an ISBN names an edition, not the work (README §7).

LENGTH is in pages: `length_hours` = pages ÷ `pages_per_hour` (media.toml), which enrichment
turns back into pages with the same setting.
"""

import re
from datetime import date
from typing import Any

from mediary.library.enums import DatePrecision, Medium
from mediary.library.media import load_media_settings
from mediary.metadata.http import HttpClient, Params, fetch_json
from mediary.metadata.settings import OpenLibrarySettings, load_metadata_settings
from mediary.metadata.types import CoverCandidate, WorkCandidate
from mediary.security.ids import is_valid_id

SOURCE = "openlibrary"
WORK_PREFIX = "/works/"
AUTHOR_PREFIX = "/authors/"
REDIRECT = "/type/redirect"
YEAR = re.compile(r"\b(\d{4})\b")


class OpenLibraryClient:
    name = SOURCE
    creator_in_query = True  # search.json q takes "author title" (`takes_creator`)

    def __init__(self, http: HttpClient, settings: OpenLibrarySettings | None = None) -> None:
        self._http = http
        self._settings = settings or load_metadata_settings().openlibrary

    @property
    def disabled_reason(self) -> str | None:
        return None

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        """Works matching `query` (title and author words both count). One request; `year`
        is ignored (a book's editions span years, the first publish year is often off)."""
        if not query.strip():
            return []
        return [parse_doc(doc, self._settings) for doc in self._search(query, limit)]

    def details(self, source_id: str) -> WorkCandidate | None:
        if not is_valid_id(SOURCE, source_id):
            return None
        work = self._work(source_id)
        if work is None:
            return None
        olid = work_id(work) or source_id
        index = self._search(f"key:{WORK_PREFIX}{olid}", 1)
        doc = next((row for row in index if work_id(row) == olid), None)
        authors = doc.get("author_name") if doc else None
        return parse_work(work, doc, self._settings, authors or self._author_names(work))

    def _search(self, query: str, limit: int) -> list[dict[str, Any]]:
        params: Params = {
            "q": query,
            "limit": limit,
            "fields": ",".join(self._settings.search_fields),
        }
        data = fetch_json(self._http, SOURCE, f"{self._settings.base_url}/search.json", params)
        docs = (data or {}).get("docs") or []
        return [doc for doc in docs if work_id(doc)]

    def _work(self, olid: str) -> dict[str, Any] | None:
        """The work record; a merged work's redirect is followed once."""
        work = self._record(f"{WORK_PREFIX}{olid}")
        if work and (work.get("type") or {}).get("key") == REDIRECT:
            target = str(work.get("location") or "").removeprefix(WORK_PREFIX)
            work = self._record(f"{WORK_PREFIX}{target}") if is_valid_id(SOURCE, target) else None
        return work

    def _record(self, path: str) -> dict[str, Any] | None:
        data = fetch_json(
            self._http, SOURCE, f"{self._settings.base_url}{path}.json", missing_ok=True
        )
        return data if isinstance(data, dict) else None

    def _author_names(self, work: dict[str, Any]) -> list[str]:
        """Names from the author records, for a work the search index doesn't have yet."""
        names: list[str] = []
        for key in author_keys(work)[: self._settings.max_authors]:
            record = self._record(f"{AUTHOR_PREFIX}{key}")
            name = str((record or {}).get("name") or "").strip()
            if name:
                names.append(name)
        return names


def work_id(record: dict[str, Any]) -> str | None:
    """The OLID of a work record or search row ("/works/OL27482W" → "OL27482W")."""
    olid = str(record.get("key") or "").removeprefix(WORK_PREFIX)
    return olid if is_valid_id(SOURCE, olid) else None


def author_keys(work: dict[str, Any]) -> list[str]:
    keys = (
        str(((entry.get("author") or {}).get("key")) or "").removeprefix(AUTHOR_PREFIX)
        for entry in work.get("authors") or []
    )
    return [key for key in keys if re.fullmatch(r"OL\d{1,12}A", key)]


def cover_url(settings: OpenLibrarySettings, cover_id: int, size: str) -> str:
    return f"{settings.covers_url}{cover_id}-{size}.jpg"


def parse_doc(doc: dict[str, Any], settings: OpenLibrarySettings) -> WorkCandidate:
    """A search row → a candidate (its CoverID as a display-only thumbnail)."""
    olid = work_id(doc) or ""
    cover = _cover_id(doc.get("cover_i"))
    thumbnails = (
        (CoverCandidate(cover_url(settings, cover, settings.thumbnail_size), SOURCE, "thumbnail"),)
        if cover
        else ()
    )
    return _candidate(olid, doc.get("title"), doc, thumbnails, doc.get("author_name") or [])


def parse_work(
    work: dict[str, Any],
    doc: dict[str, Any] | None,
    settings: OpenLibrarySettings,
    authors: list[str],
) -> WorkCandidate:
    """A work record (+ its search row, if indexed) → a candidate with its covers."""
    olid = work_id(work) or ""
    ids = [cover for cover in map(_cover_id, work.get("covers") or []) if cover]
    if not ids and doc and _cover_id(doc.get("cover_i")):
        ids = [int(doc["cover_i"])]
    covers = tuple(
        CoverCandidate(cover_url(settings, cover, settings.cover_size), SOURCE, "cover")
        for cover in list(dict.fromkeys(ids))[: settings.max_covers]
    )
    row = doc or {}
    if row.get("first_publish_year") is None:
        row = {**row, "first_publish_year": _year(work.get("first_publish_date"))}
    return _candidate(olid, work.get("title") or row.get("title"), row, covers, authors)


def _candidate(
    olid: str,
    title: object,
    row: dict[str, Any],
    covers: tuple[CoverCandidate, ...],
    authors: list[str],
) -> WorkCandidate:
    year = row.get("first_publish_year")
    released = date(year, 1, 1) if isinstance(year, int) and 0 < year <= 9999 else None
    pages = row.get("number_of_pages_median")
    pages = pages if isinstance(pages, int) and pages > 0 else None
    details: dict[str, Any] = {
        "authors": list(dict.fromkeys(str(name).strip() for name in authors if str(name).strip()))
    }
    return WorkCandidate(
        source=SOURCE,
        source_id=olid,
        title=str(title or "").strip(),
        release_date=released,
        release_precision=DatePrecision.YEAR if released else DatePrecision.UNKNOWN,
        external_ids={SOURCE: olid} if olid else {},
        length_hours=pages_to_hours(pages),
        covers=covers,
        details=details,
    )


def pages_to_hours(pages: int | None) -> float | None:
    """A page count as estimated hours (`pages_per_hour`, media.toml)."""
    per_hour = load_media_settings()[Medium.BOOK].pages_per_hour
    return pages / per_hour if pages and per_hour else None


def _cover_id(value: object) -> int | None:
    # Open Library lists a removed cover as -1.
    return value if isinstance(value, int) and value > 0 else None


def _year(text: object) -> int | None:
    found = YEAR.search(str(text or ""))
    return int(found.group(1)) if found else None
