"""Album enrichment and the album library columns (stage 34; no network)."""

import uuid
from datetime import date
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from mediary.imports.enrichment import run_enrichment
from mediary.library.enums import DatePrecision, Medium
from mediary.library.models import Work
from mediary.library.rules import new_entry
from mediary.metadata.types import WorkCandidate
from tests.imports.test_film_enrichment import add_work, load

OK_COMPUTER = "b1392450-e666-3926-a536-22c65f834433"
MB = "musicbrainz_release_group"


class FakeMusicBrainz:
    name = MB
    disabled_reason = None

    def __init__(self, albums: list[WorkCandidate]) -> None:
        self.albums = albums

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        return [album for album in self.albums if album.title == query][:limit]

    def details(self, source_id: str) -> WorkCandidate | None:
        return next((album for album in self.albums if album.source_id == source_id), None)


def ok_computer() -> WorkCandidate:
    return WorkCandidate(
        source=MB,
        source_id=OK_COMPUTER,
        title="OK Computer",
        release_date=date(1997, 5, 21),
        release_precision=DatePrecision.DAY,
        external_ids={MB: OK_COMPUTER, "wikidata": "Q202996"},
        length_hours=53 / 60,
        details={
            "artists": ["Radiohead"],
            "artist_credit": "Radiohead",
            "kind": "Album",
            "secondary_types": [],
            "genres": ["alternative rock"],
            "tracks": 12,
            "runtime": 53,
        },
    )


def test_album_enrichment_stores_artists_tracks_and_runtime(
    sessions: sessionmaker[Session],
) -> None:
    album = add_work(sessions, "OK Computer", Medium.ALBUM, 1997)

    report = run_enrichment(sessions, [FakeMusicBrainz([ok_computer()])], None, medium=Medium.ALBUM)

    assert (report.read, report.updated) == (1, 1)
    work, ids = load(sessions, album)
    assert ids == {MB: OK_COMPUTER, "wikidata": "Q202996"}
    assert work.length == 53  # minutes, the album unit (media.toml)
    assert work.details == {
        "artists": ["Radiohead"],
        "artist_credit": "Radiohead",
        "genres": ["alternative rock"],
        "tracks": 12,
    }


def add_album(sessions: sessionmaker[Session], details: dict[str, Any]) -> uuid.UUID:
    with sessions.begin() as db:
        work = Work(medium=Medium.ALBUM, original_title="OK Computer", length=53, details=details)
        entry = new_entry(work)
        db.add(entry)
        db.flush()
        return entry.id


def test_library_rows_show_artist_tracks_and_runtime(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    add_album(sessions, {"artists": ["Radiohead"], "tracks": 12})
    body = app_client.get("/api/library", params={"medium": "album"}).json()

    [item] = [item for group in body["groups"] for item in group["items"]]
    assert (item["creators"], item["parts"], item["length"]) == (["Radiohead"], 12, 53)
    games = app_client.get("/api/library", params={"medium": "game"}).json()
    assert games["total"] == 0


def test_a_non_integer_track_count_is_no_parts(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    add_album(sessions, {"tracks": "12"})
    body = app_client.get("/api/library", params={"medium": "album"}).json()
    [item] = [item for group in body["groups"] for item in group["items"]]
    assert item["parts"] is None


# --- the artist in enrichment (after stage 35) ------------------------------------------------


class SearchingMusicBrainz(FakeMusicBrainz):
    """Free-text search like MusicBrainz's: a hit whose title is in the query; records it."""

    creator_in_query = True

    def __init__(self, albums: list[WorkCandidate]) -> None:
        super().__init__(albums)
        self.queries: list[str] = []

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        self.queries.append(query)
        return [album for album in self.albums if album.title.casefold() in query.casefold()]


def test_album_enrichment_searches_artist_and_title(sessions: sessionmaker[Session]) -> None:
    album = add_work(
        sessions, "OK Computer", Medium.ALBUM, 1997, details={"artists": ["Radiohead"]}
    )
    source = SearchingMusicBrainz([ok_computer()])

    run_enrichment(sessions, [source], None, medium=Medium.ALBUM)

    assert source.queries == ["Radiohead OK Computer"]
    assert load(sessions, album)[1][MB] == OK_COMPUTER


class RecordingWikidata:
    """A SOURCE without `creator_in_query`: records its queries, finds nothing."""

    name = "wikidata"
    disabled_reason = None

    def __init__(self) -> None:
        self.queries: list[str] = []

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        self.queries.append(query)
        return []

    def details(self, source_id: str) -> WorkCandidate | None:
        return None


def test_wikidata_is_searched_by_the_title_alone(sessions: sessionmaker[Session]) -> None:
    # K.27: "Radiohead OK Computer" finds nothing on Wikidata, so no Polish title came from it.
    add_work(sessions, "OK Computer", Medium.ALBUM, 1997, details={"artists": ["Radiohead"]})
    musicbrainz, wikidata = SearchingMusicBrainz([ok_computer()]), RecordingWikidata()

    run_enrichment(sessions, [musicbrainz, wikidata], None, medium=Medium.ALBUM)

    assert musicbrainz.queries == ["Radiohead OK Computer"]
    assert wikidata.queries == ["OK Computer"]


def test_another_artists_album_of_the_same_title_is_not_accepted(
    sessions: sessionmaker[Session],
) -> None:
    album = add_work(sessions, "OK Computer", Medium.ALBUM, 1997, details={"artists": ["Coldplay"]})

    report = run_enrichment(
        sessions, [SearchingMusicBrainz([ok_computer()])], None, medium=Medium.ALBUM
    )

    assert MB not in load(sessions, album)[1]
    assert report.updated == 0  # ranked for IMPORT REVIEW instead
