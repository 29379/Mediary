"""A TV show through QUICK-ADD (stage 38): TMDB TV details by ID (seasons, episodes, episode
runtime, creators), LENGTH = episodes x runtime in minutes, scored as hours, a 2:3 poster, a
TVmaze poster when TMDB has no key, and the TV fields of the library and entry APIs. No network.
"""

import io
import json
import uuid
from collections.abc import Callable
from datetime import date
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session, sessionmaker

from mediary.config import ApiKeys
from mediary.covers import service
from mediary.covers.pipeline import CoverPipeline, cover_sources
from mediary.covers.storage import CoverStore
from mediary.library import quick_add
from mediary.library.enums import Medium
from mediary.library.models import Entry, EntrySession, Work
from mediary.library.service import NewWork
from mediary.metadata.http import HttpClient, load_sources_settings
from mediary.metadata.registry import length_source, match_sources

KEYS = ApiKeys(rawg="", tmdb="secret-tmdb-key", steam="", discogs="")
NO_KEYS = ApiKeys(rawg="", tmdb="", steam="", discogs="")
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "metadata"
POSTER = "https://image.tmdb.org/t/p/w780/harbour.jpg"

type Site = Callable[[httpx.Request], httpx.Response]


def jpeg(size: tuple[int, int] = (780, 1170)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, "teal").save(buffer, format="JPEG")
    return buffer.getvalue()


def tv_site(request: httpx.Request) -> httpx.Response:
    url = request.url
    if url.host == "api.themoviedb.org" and url.path == "/3/tv/9999101":
        return httpx.Response(200, content=(FIXTURES / "tmdb" / "tv_9999101.json").read_bytes())
    if url.host == "api.tvmaze.com" and url.path == "/shows/156":
        return httpx.Response(200, content=(FIXTURES / "tvmaze" / "show_156.json").read_bytes())
    if url.host == "api.tvmaze.com" and url.path == "/lookup/shows":
        return httpx.Response(404, json={})
    if url.host in ("image.tmdb.org", "static.tvmaze.com"):
        return httpx.Response(200, content=jpeg())
    return httpx.Response(404, json={})


def client_for(site: Site, tmp_path: Path) -> HttpClient:
    return HttpClient(
        load_sources_settings(),
        tmp_path / "cache",
        transport=httpx.MockTransport(site),
        clock=lambda: 0.0,
        sleep=lambda _: None,
    )


def add_show(
    sessions: sessionmaker[Session], title: str, ids: dict[str, str]
) -> tuple[uuid.UUID, uuid.UUID]:
    with sessions.begin() as db:
        new = NewWork(medium=Medium.TV, title=title, external_ids=ids)
        entry = quick_add.quick_add(db, new, None, date(2026, 12, 23))
        return entry.work_id, entry.id


def complete(
    sessions: sessionmaker[Session], tmp_path: Path, keys: ApiKeys, ids: tuple[uuid.UUID, uuid.UUID]
) -> dict[str, object]:
    store = CoverStore.for_data_dir(tmp_path / "data")
    with client_for(tv_site, tmp_path) as http:
        pipeline = CoverPipeline(sessions, store, http, cover_sources(http, keys))
        return dict(
            quick_add.complete_entry(
                sessions,
                match_sources(Medium.TV, http, keys),
                length_source(Medium.TV, http),
                pipeline,
                *ids,
            )
        )


def test_tv_cover_sources_follow_covers_toml(tmp_path: Path) -> None:
    with client_for(tv_site, tmp_path) as http:
        sources = cover_sources(http, KEYS)
    assert [s.name for s in sources[Medium.TV]] == ["tmdb_tv", "tvmaze", "wikidata"]


def test_quick_add_of_a_show_fills_it_scores_18_hours_and_gets_a_2_3_poster(
    sessions: sessionmaker[Session], app_client: TestClient, tmp_path: Path
) -> None:
    """AC1: 24 episodes x 45 min = LENGTH 1080 min = 18 h in the score breakdown."""
    ids = add_show(sessions, "Harbour Lights", {"tmdb_tv": "9999101"})

    result = complete(sessions, tmp_path, KEYS, ids)

    assert result["cover"]["status"] == "fetched"  # type: ignore[index]
    with sessions() as db:
        work = db.get_one(Work, ids[0])
        assert work.length == 1080
        assert work.details["creators"] == ["Anna Nowak", "Jan Kowalski"]
        assert (work.details["seasons"], work.details["episodes"]) == (2, 24)
        assert work.polish_title == "Światła portu"
        [cover] = service.entry_covers(db, ids[1])
        assert (cover.source, cover.url) == ("tmdb_tv", POSTER)
        assert cover.derivative_key is not None
    store = CoverStore.for_data_dir(tmp_path / "data")
    with Image.open(store.derivative_path("full", cover.derivative_key)) as full:
        assert full.size == (720, 1080)

    library = app_client.get("/api/library", params={"medium": "tv"}).json()
    [item] = [item for group in library["groups"] for item in group["items"]]
    assert (item["length"], item["sections"], item["parts"]) == (1080, 2, 24)
    assert item["creators"] == ["Anna Nowak", "Jan Kowalski"]
    assert item["breakdown"]["est_hours"] == 18
    assert item["breakdown"]["length_estimated"] is False


def test_progress_counts_episodes_out_of_the_shows_parts(
    sessions: sessionmaker[Session], app_client: TestClient, tmp_path: Path
) -> None:
    """AC3: PROGRESS is entered in episodes ("12 / 24 episodes")."""
    ids = add_show(sessions, "Harbour Lights", {"tmdb_tv": "9999101"})
    complete(sessions, tmp_path, KEYS, ids)
    with sessions() as db:
        session_id = db.get_one(Entry, ids[1]).sessions[0].id

    response = app_client.patch(
        f"/api/sessions/{session_id}",
        json={"status": "in_progress", "progress": 12},
    )

    assert response.status_code == 200, response.text
    work = response.json()["work"]
    assert (work["length_unit"], work["progress_unit"], work["progress_total"]) == (
        "minutes",
        "episodes",
        24,
    )
    with sessions() as db:
        assert db.get_one(EntrySession, session_id).progress == 12
    library = app_client.get("/api/library", params={"medium": "tv"}).json()
    [item] = [item for group in library["groups"] for item in group["items"]]
    assert item["progress"] == 12
    film = app_client.post(
        "/api/quick-add", json={"medium": "film", "title": "Heat", "external_ids": {}}
    )
    assert film.json()["entry"]["work"]["progress_unit"] == "minutes"
    assert film.json()["entry"]["work"]["progress_total"] is None


def test_without_a_tmdb_key_the_poster_comes_from_tvmaze(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    ids = add_show(sessions, "Twin Peaks", {"tvmaze": "156"})

    result = complete(sessions, tmp_path, NO_KEYS, ids)

    assert result["cover"]["status"] == "fetched"  # type: ignore[index]
    with sessions() as db:
        work = db.get_one(Work, ids[0])
        assert work.length == 2975  # the 48 episodes' runtimes, in minutes
        assert {(i.source, i.value) for i in work.external_ids} >= {
            ("tvmaze", "156"),
            ("imdb", "tt0098936"),
        }
        [cover] = service.entry_covers(db, ids[1])
        assert cover.source == "tvmaze"
        assert json.dumps(cover.url).startswith('"https://static.tvmaze.com/')
