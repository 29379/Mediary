"""A film's cover: the real TMDB client and pipeline over a mocked transport (no network)."""

import io
import json
import uuid
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from PIL import Image
from sqlalchemy.orm import Session, sessionmaker

from mediary.config import ApiKeys
from mediary.covers import service
from mediary.covers.pipeline import CoverPipeline, FetchStatus, cover_sources
from mediary.covers.storage import CoverStore
from mediary.library.enums import Medium
from mediary.library.models import Work, WorkExternalId
from mediary.library.rules import new_entry
from mediary.metadata.http import HttpClient, load_sources_settings

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "metadata" / "tmdb"
KEYS = ApiKeys(rawg="", tmdb="secret-tmdb-key", steam="", discogs="")


def poster(size: tuple[int, int] = (780, 1170)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, "navy").save(buffer, format="PNG")
    return buffer.getvalue()


def tmdb_site(request: httpx.Request) -> httpx.Response:
    if request.url.host == "api.themoviedb.org" and request.url.path == "/3/movie/329865":
        return httpx.Response(200, json=json.loads((FIXTURES / "movie_329865.json").read_text()))
    if request.url.host == "image.tmdb.org" and request.url.path.startswith("/t/p/w780/"):
        return httpx.Response(200, content=poster())
    return httpx.Response(404)


@pytest.fixture
def http(tmp_path: Path) -> Iterator[HttpClient]:
    with HttpClient(
        load_sources_settings(),
        tmp_path / "cache",
        transport=httpx.MockTransport(tmdb_site),
        clock=lambda: 0.0,
        sleep=lambda _: None,
    ) as client:
        yield client


def test_film_cover_sources_follow_covers_toml(http: HttpClient) -> None:
    sources = cover_sources(http, KEYS)
    assert [s.name for s in sources[Medium.FILM]] == ["tmdb_movie", "wikidata"]
    assert [s.name for s in sources[Medium.GAME]] == ["steam", "steamgriddb", "rawg", "wikidata"]


def test_a_film_gets_its_tmdb_poster_at_2_3(
    sessions: sessionmaker[Session], http: HttpClient, tmp_path: Path
) -> None:
    with sessions.begin() as db:
        work = Work(medium=Medium.FILM, original_title="Arrival")
        work.external_ids.append(WorkExternalId(source="tmdb_movie", value="329865"))
        entry = new_entry(work)
        db.add(entry)
        db.flush()
        entry_id: uuid.UUID = entry.id
    store = CoverStore.for_data_dir(tmp_path / "data")

    result = CoverPipeline(sessions, store, http, cover_sources(http, KEYS)).fetch(entry_id)

    assert result.status is FetchStatus.FETCHED
    assert result.message == "new cover from tmdb_movie (poster)"
    with sessions() as db:
        [cover] = service.entry_covers(db, entry_id)
    assert cover.url.endswith("/w780/x2FJsf1ElAgr63Y3PNPtJrcmpoe.jpg")
    assert cover.derivative_key is not None
    with Image.open(store.derivative_path("full", cover.derivative_key)) as full:
        assert full.size == (720, 1080)
