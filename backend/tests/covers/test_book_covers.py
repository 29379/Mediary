"""A book through QUICK-ADD: Open Library details by OLID, a 2:3 cover built from the CoverID
(old covers redirect to archive.org), the manual path, and pages → hours in the score
(stage 36; no network)."""

import io
import uuid
from collections.abc import Callable
from datetime import date
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session, sessionmaker

from mediary.config import ApiKeys
from mediary.covers import service
from mediary.covers.pipeline import CoverPipeline, FetchStatus, cover_sources
from mediary.covers.storage import CoverStore
from mediary.library import quick_add
from mediary.library.enums import Medium
from mediary.library.models import Work, WorkExternalId
from mediary.library.rules import new_entry
from mediary.library.service import NewWork
from mediary.metadata.http import HttpClient, load_sources_settings
from mediary.metadata.registry import length_source, match_sources

HOBBIT = "OL27482W"
KEYS = ApiKeys(rawg="", tmdb="", steam="", discogs="")
COVER = "https://covers.openlibrary.org/b/id/14627509-L.jpg"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "metadata" / "openlibrary"

type Site = Callable[[httpx.Request], httpx.Response]


def jpeg(size: tuple[int, int] = (500, 790)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, "navy").save(buffer, format="JPEG")
    return buffer.getvalue()


def open_library(request: httpx.Request) -> httpx.Response:
    """Recorded Open Library answers for The Hobbit, then its cover by CoverID."""
    url = request.url
    if url.host == "openlibrary.org":
        if url.path == f"/works/{HOBBIT}.json":
            return httpx.Response(200, content=(FIXTURES / "work_OL27482W.json").read_bytes())
        if url.path == "/search.json" and url.params["q"] == f"key:/works/{HOBBIT}":
            return httpx.Response(200, content=(FIXTURES / "key_OL27482W.json").read_bytes())
        return httpx.Response(404)
    if str(url) == COVER:
        return httpx.Response(200, content=jpeg())
    return httpx.Response(404)


def client_for(site: Site, tmp_path: Path) -> HttpClient:
    return HttpClient(
        load_sources_settings(),
        tmp_path / "cache",
        transport=httpx.MockTransport(site),
        clock=lambda: 0.0,
        sleep=lambda _: None,
    )


def add_book(sessions: sessionmaker[Session], ids: dict[str, str]) -> uuid.UUID:
    with sessions.begin() as db:
        work = Work(medium=Medium.BOOK, original_title="The Hobbit")
        work.external_ids = [WorkExternalId(source=s, value=v) for s, v in ids.items()]
        entry = new_entry(work)
        db.add(entry)
        db.flush()
        return entry.id


def test_book_cover_sources_follow_covers_toml(tmp_path: Path) -> None:
    with client_for(open_library, tmp_path) as http:
        sources = cover_sources(http, KEYS)
    assert [s.name for s in sources[Medium.BOOK]] == ["openlibrary", "wikidata"]


def test_quick_add_of_a_book_fills_it_and_gives_a_2_3_cover_by_cover_id(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    """AC1: a picked Open Library hit → details by OLID (author, pages) → the CoverID cover."""
    with sessions.begin() as db:
        new = NewWork(medium=Medium.BOOK, title="The Hobbit", external_ids={"openlibrary": HOBBIT})
        entry = quick_add.quick_add(db, new, None, date(2026, 12, 23))
        work_id, entry_id = entry.work_id, entry.id
    store = CoverStore.for_data_dir(tmp_path / "data")
    requested: list[str] = []

    def site(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return open_library(request)

    with client_for(site, tmp_path) as http:
        pipeline = CoverPipeline(sessions, store, http, cover_sources(http, KEYS))
        result = quick_add.complete_entry(
            sessions,
            match_sources(Medium.BOOK, http, KEYS),
            length_source(Medium.BOOK, http),
            pipeline,
            work_id,
            entry_id,
        )

    assert result["cover"]["status"] == "fetched"
    with sessions() as db:
        work = db.get_one(Work, work_id)
        assert work.length == 310  # pages (the median edition), back from 7.75 h
        assert work.details["authors"] == ["J.R.R. Tolkien"]
        assert work.release_date == date(1937, 1, 1)
        [cover] = service.entry_covers(db, entry_id)
        assert (cover.source, cover.url) == ("openlibrary", COVER)
        assert cover.derivative_key is not None
    with Image.open(store.derivative_path("full", cover.derivative_key)) as full:
        assert full.size == (720, 1080)
    assert requested and not [url for url in requested if "/isbn/" in url]  # AC2


def test_an_old_cover_redirects_to_archive_org_and_is_allowed(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    archive = "https://archive.org/download/olcovers25/olcovers25-L.zip/255844-L.jpg"

    def site(request: httpx.Request) -> httpx.Response:
        if str(request.url) == COVER:
            return httpx.Response(302, headers={"location": archive})
        if str(request.url) == archive:
            return httpx.Response(200, content=jpeg())
        return open_library(request)

    entry_id = add_book(sessions, {"openlibrary": HOBBIT})
    store = CoverStore.for_data_dir(tmp_path / "data")
    with client_for(site, tmp_path) as http:
        result = CoverPipeline(sessions, store, http, cover_sources(http, KEYS)).fetch(entry_id)

    assert result.status is FetchStatus.FETCHED, result.warnings


def test_a_redirect_off_the_allowed_hosts_is_refused(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    def site(request: httpx.Request) -> httpx.Response:
        if str(request.url) == COVER:
            return httpx.Response(302, headers={"location": "https://evil.example.com/x.jpg"})
        return open_library(request)

    entry_id = add_book(sessions, {"openlibrary": HOBBIT})
    store = CoverStore.for_data_dir(tmp_path / "data")
    with client_for(site, tmp_path) as http:
        result = CoverPipeline(sessions, store, http, cover_sources(http, KEYS)).fetch(entry_id)

    assert result.status is FetchStatus.EXHAUSTED
    assert any("download refused" in warning for warning in result.warnings)


def test_a_manual_book_keeps_author_pages_and_year_and_scores_pages_as_hours(
    app_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC4 + AC3: a book typed by hand (no search hit) with author / pages / year; 400 pages
    are 10 estimated hours with the default 40 pages / h."""
    monkeypatch.setattr(quick_add, "run_complete_entry", lambda *_, **__: {"enrichment": {}})
    body = {
        "medium": "book",
        "title": "A Self-Published Novel",
        "release_date": "2019-01-01",
        "release_precision": "year",
        "length": 400,
        "details": {"authors": ["Jan Kowalski"]},
        "external_ids": {},
    }

    added = app_client.post("/api/quick-add", json=body)

    assert added.status_code == 201, added.text
    library = app_client.get("/api/library", params={"medium": "book"}).json()
    [item] = [item for group in library["groups"] for item in group["items"]]
    assert (item["length"], item["creators"]) == (400, ["Jan Kowalski"])
    assert item["release_date"] == "2019-01-01"
    assert item["breakdown"]["est_hours"] == 10
    assert item["breakdown"]["length_estimated"] is False
