"""An album's cover: Cover Art Archive through the real pipeline, its archive.org redirects
checked hop by hop, cropped to 1:1 (no network)."""

import io
import uuid
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path

import httpx
import pytest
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

OK_COMPUTER = "b1392450-e666-3926-a536-22c65f834433"
KEYS = ApiKeys(rawg="", tmdb="", steam="", discogs="")
FRONT = f"/release-group/{OK_COMPUTER}/front-1200"
ARCHIVE_PATH = "/download/mbid-x/mbid-x-1_thumb1200.jpg"
NODE = "https://dn720706.ca.archive.org/0/items/mbid-x/mbid-x-1_thumb1200.jpg"

type Site = Callable[[httpx.Request], httpx.Response]


def front(size: tuple[int, int] = (1200, 1188)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, "teal").save(buffer, format="JPEG")
    return buffer.getvalue()


def caa(final: str = NODE) -> Site:
    """CAA → archive.org → a storage node, as recorded on 23/12/2026."""

    def answer(request: httpx.Request) -> httpx.Response:
        url = request.url
        if url.host == "coverartarchive.org" and url.path == FRONT:
            return httpx.Response(307, headers={"location": f"https://archive.org{ARCHIVE_PATH}"})
        if url.host == "archive.org" and url.path == ARCHIVE_PATH:
            return httpx.Response(302, headers={"location": final})
        if str(url) == final and url.host.endswith("archive.org"):
            return httpx.Response(200, content=front())
        return httpx.Response(404)

    return answer


def client_for(site: Site, tmp_path: Path) -> HttpClient:
    return HttpClient(
        load_sources_settings(),
        tmp_path / "cache",
        transport=httpx.MockTransport(site),
        clock=lambda: 0.0,
        sleep=lambda _: None,
    )


@pytest.fixture
def http(tmp_path: Path) -> Iterator[HttpClient]:
    with client_for(caa(), tmp_path) as client:
        yield client


def add_album(sessions: sessionmaker[Session], ids: dict[str, str]) -> uuid.UUID:
    with sessions.begin() as db:
        work = Work(medium=Medium.ALBUM, original_title="OK Computer")
        work.external_ids = [WorkExternalId(source=s, value=v) for s, v in ids.items()]
        entry = new_entry(work)
        db.add(entry)
        db.flush()
        return entry.id


def test_album_cover_sources_follow_covers_toml(http: HttpClient) -> None:
    sources = cover_sources(http, KEYS)
    assert [s.name for s in sources[Medium.ALBUM]] == ["coverartarchive", "wikidata"]
    assert [s.name for s in sources[Medium.FILM]] == ["tmdb_movie", "wikidata"]
    assert [s.name for s in sources[Medium.GAME]] == ["steam", "steamgriddb", "rawg", "wikidata"]


def test_an_album_gets_a_square_cover_from_cover_art_archive(
    sessions: sessionmaker[Session], http: HttpClient, tmp_path: Path
) -> None:
    entry_id = add_album(sessions, {"musicbrainz_release_group": OK_COMPUTER})
    store = CoverStore.for_data_dir(tmp_path / "data")

    result = CoverPipeline(sessions, store, http, cover_sources(http, KEYS)).fetch(entry_id)

    assert result.status is FetchStatus.FETCHED, result.warnings
    assert result.message == "new cover from coverartarchive (front)"
    with sessions() as db:
        [cover] = service.entry_covers(db, entry_id)
    assert cover.url == f"https://coverartarchive.org{FRONT}"
    assert cover.derivative_key is not None
    with Image.open(store.derivative_path("full", cover.derivative_key)) as full:
        assert full.size == (1000, 1000)


def test_a_redirect_off_the_allowed_hosts_is_refused(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    entry_id = add_album(sessions, {"musicbrainz_release_group": OK_COMPUTER})
    store = CoverStore.for_data_dir(tmp_path / "data")
    with client_for(caa("https://evil.example.com/x.jpg"), tmp_path) as http:
        result = CoverPipeline(sessions, store, http, cover_sources(http, KEYS)).fetch(entry_id)

    assert result.status is FetchStatus.EXHAUSTED
    assert any("download refused" in warning for warning in result.warnings)


def test_an_album_without_a_musicbrainz_id_asks_for_enrichment(
    sessions: sessionmaker[Session], http: HttpClient, tmp_path: Path
) -> None:
    entry_id = add_album(sessions, {})
    store = CoverStore.for_data_dir(tmp_path / "data")

    result = CoverPipeline(sessions, store, http, cover_sources(http, KEYS)).fetch(entry_id)

    assert result.status is FetchStatus.EXHAUSTED
    assert "run enrichment first" in result.message


MB_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "metadata" / "musicbrainz"


def musicbrainz_and_caa(request: httpx.Request) -> httpx.Response:
    """Recorded MusicBrainz answers for OK Computer, then the CAA redirect chain."""
    path = request.url.path
    if request.url.host == "musicbrainz.org":
        if path == f"/ws/2/release-group/{OK_COMPUTER}":
            name = f"release_group_{OK_COMPUTER}.json"
        elif path == "/ws/2/release" and request.url.params.get("release-group") == OK_COMPUTER:
            name = f"releases_{OK_COMPUTER}.json"
        else:
            return httpx.Response(404)
        return httpx.Response(200, content=(MB_FIXTURES / name).read_bytes())
    if request.url.host == "query.wikidata.org":  # the Wikidata ID MusicBrainz links
        return httpx.Response(200, json={"results": {"bindings": []}})
    return caa()(request)


def test_quick_add_of_an_album_fills_it_and_gives_a_square_cover(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    """AC2: a picked MusicBrainz hit → details by ID (artist, tracks, runtime) → CAA cover."""
    with sessions.begin() as db:
        new = NewWork(
            medium=Medium.ALBUM,
            title="OK Computer",
            external_ids={"musicbrainz_release_group": OK_COMPUTER},
        )
        entry = quick_add.quick_add(db, new, None, date(2026, 12, 23))
        work_id, entry_id = entry.work_id, entry.id
    store = CoverStore.for_data_dir(tmp_path / "data")

    with client_for(musicbrainz_and_caa, tmp_path) as http:
        pipeline = CoverPipeline(sessions, store, http, cover_sources(http, KEYS))
        result = quick_add.complete_entry(
            sessions,
            match_sources(Medium.ALBUM, http, KEYS),
            length_source(Medium.ALBUM, http),
            pipeline,
            work_id,
            entry_id,
        )

    assert result["cover"]["status"] == "fetched"
    with sessions() as db:
        work = db.get_one(Work, work_id)
        assert work.length == 53
        assert (work.details["artists"], work.details["tracks"]) == (["Radiohead"], 12)
        assert {i.source: i.value for i in work.external_ids}["wikidata"] == "Q202996"
        [cover] = service.entry_covers(db, entry_id)
        assert cover.source == "coverartarchive"
        assert cover.derivative_key is not None
    with Image.open(store.derivative_path("full", cover.derivative_key)) as full:
        assert full.size == (1000, 1000)
