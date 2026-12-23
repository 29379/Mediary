"""Film enrichment, the enrichment API's `medium` and the A5 refresh (no network)."""

import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from mediary.imports import enrichment, refresh
from mediary.imports.enrichment import run_enrichment
from mediary.imports.review import list_review_items
from mediary.library.enums import DatePrecision, Medium
from mediary.library.models import Work, WorkExternalId
from mediary.library.rules import new_entry
from mediary.metadata.types import SourceError, WorkCandidate, fetched_on_key

FETCHED = fetched_on_key("tmdb_movie")


class FakeTmdb:
    """A TMDB stand-in: search by title, details by id; records every call."""

    name = "tmdb_movie"

    def __init__(self, films: list[WorkCandidate], *, error: str = "") -> None:
        self.films = films
        self.error = error
        self.searches: list[str] = []
        self.lookups: list[str] = []

    @property
    def disabled_reason(self) -> str | None:
        return None

    def search(self, query: str, limit: int = 5, *, year: int | None = None) -> list[WorkCandidate]:
        self.searches.append(query)
        return [film for film in self.films if film.title == query][:limit]

    def details(self, source_id: str) -> WorkCandidate | None:
        self.lookups.append(source_id)
        if self.error:
            raise SourceError(self.name, self.error)
        return next((film for film in self.films if film.source_id == source_id), None)


def arrival(fetched_on: str = "2026-12-20", directors: list[str] | None = None) -> WorkCandidate:
    return WorkCandidate(
        source="tmdb_movie",
        source_id="329865",
        title="Arrival",
        polish_title="Nowy początek",
        release_date=date(2016, 11, 10),
        release_precision=DatePrecision.DAY,
        external_ids={"tmdb_movie": "329865", "imdb": "tt2543164"},
        length_hours=116 / 60,
        details={
            "directors": directors or ["Denis Villeneuve"],
            "genres": ["Drama"],
            "runtime": 116,
            FETCHED: fetched_on,
        },
    )


def add_work(
    sessions: sessionmaker[Session],
    title: str,
    medium: Medium,
    year: int | None = None,
    *,
    ids: dict[str, str] | None = None,
    details: dict[str, Any] | None = None,
) -> uuid.UUID:
    with sessions.begin() as db:
        work = Work(
            medium=medium,
            original_title=title,
            release_date=date(year, 1, 1) if year else None,
            release_precision=DatePrecision.YEAR if year else DatePrecision.UNKNOWN,
            details=details or {},
        )
        work.external_ids = [WorkExternalId(source=s, value=v) for s, v in (ids or {}).items()]
        db.add(new_entry(work))
        db.flush()
        return work.id


def load(sessions: sessionmaker[Session], work_id: uuid.UUID) -> tuple[Work, dict[str, str]]:
    with sessions() as db:
        work = db.get_one(Work, work_id)
        ids = {external.source: external.value for external in work.external_ids}
        db.expunge(work)
        return work, ids


# --- enrichment by MEDIUM ---------------------------------------------------------------------


def test_film_enrichment_fills_ids_details_and_runtime(sessions: sessionmaker[Session]) -> None:
    film = add_work(sessions, "Arrival", Medium.FILM, 2016)
    game = add_work(sessions, "Arrival", Medium.GAME, 2016)
    tmdb = FakeTmdb([arrival()])

    report = run_enrichment(sessions, [tmdb], None, medium=Medium.FILM)

    assert (report.read, report.updated) == (1, 1)
    assert report.counts == {"matched by title + year": 1, "lengths filled": 1}
    work, ids = load(sessions, film)
    assert ids == {"tmdb_movie": "329865", "imdb": "tt2543164"}
    assert work.polish_title == "Nowy początek"
    assert (work.release_date, work.release_precision) == (date(2016, 11, 10), DatePrecision.DAY)
    assert work.length == 116  # minutes, the film unit (media.toml)
    assert work.details == {
        "directors": ["Denis Villeneuve"],
        "genres": ["Drama"],
        FETCHED: "2026-12-20",
    }
    untouched, game_ids = load(sessions, game)  # games are not enriched by a film run
    assert (game_ids, untouched.details) == ({}, {})


def test_film_enrichment_after_quick_add_looks_up_by_id(sessions: sessionmaker[Session]) -> None:
    film = add_work(sessions, "Arrival", Medium.FILM, ids={"tmdb_movie": "329865"})
    tmdb = FakeTmdb([arrival()])

    report = enrichment.enrich_work(sessions, [tmdb], None, film)

    assert report.counts["details fetched by id"] == 1
    assert (tmdb.searches, tmdb.lookups) == ([], ["329865"])
    work, _ = load(sessions, film)
    assert work.length == 116 and work.details["directors"] == ["Denis Villeneuve"]


def test_enrichment_runner_per_medium() -> None:
    assert enrichment.enrichment_runner(Medium.GAME) is enrichment.run_game_enrichment
    film = enrichment.enrichment_runner(Medium.FILM)
    assert getattr(film, "keywords", None) == {"medium": Medium.FILM}


def test_api_enrichment_takes_a_medium(
    app_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, Any]] = []

    def fake(*_: Any, **kwargs: Any) -> Any:
        calls.append(kwargs)
        return enrichment.ImportReport(importer="enrichment", read=2)

    monkeypatch.setattr(enrichment, "run_medium_enrichment", fake)

    response = app_client.post("/api/imports/enrichment", json={"medium": "film", "limit": 2})
    assert response.status_code == 202
    app_client.app.state.jobs.wait_idle()

    job = app_client.get(f"/api/jobs/{response.json()['job_id']}").json()
    assert (job["status"], job["result"]["read"]) == ("succeeded", 2)
    assert calls[0]["medium"] is Medium.FILM and calls[0]["limit"] == 2
    unknown = app_client.post("/api/imports/enrichment", json={"medium": "comic"})
    assert unknown.status_code == 422


# --- A5 refresh -------------------------------------------------------------------------------


def test_stale_sources() -> None:
    today = date(2026, 12, 20)
    old = (today - timedelta(days=180)).isoformat()
    recent = (today - timedelta(days=179)).isoformat()

    assert refresh.stale_sources({"tmdb_movie"}, {FETCHED: old}, today) == ["tmdb_movie"]
    assert refresh.stale_sources({"tmdb_movie"}, {FETCHED: recent}, today) == []
    assert refresh.stale_sources({"tmdb_movie"}, {}, today) == ["tmdb_movie"]  # never stamped
    assert refresh.stale_sources({"tmdb_movie"}, {FETCHED: "junk"}, today) == ["tmdb_movie"]
    assert refresh.stale_sources({"steam", "wikidata"}, {}, today) == []  # no keep-by limit


def test_refresh_overwrites_source_details_and_keeps_user_fields(
    sessions: sessionmaker[Session],
) -> None:
    film = add_work(
        sessions,
        "Arrival",
        Medium.FILM,
        2016,
        ids={"tmdb_movie": "329865"},
        details={"directors": ["Old Name"], FETCHED: "2026-01-01", "note": "mine"},
    )
    with sessions.begin() as db:
        db.get_one(Work, film).polish_title = "Mój tytuł"
    tmdb = FakeTmdb([arrival(fetched_on="2026-12-20", directors=["Denis Villeneuve"])])

    report = refresh.refresh_work(sessions, [tmdb], film)

    assert report.updated == 1
    work, _ = load(sessions, film)
    assert work.details["directors"] == ["Denis Villeneuve"]
    assert work.details[FETCHED] == "2026-12-20"
    assert work.details["note"] == "mine"
    assert work.polish_title == "Mój tytuł"  # edited by the user: kept
    assert work.length == 116  # was empty: filled


def test_refresh_failure_changes_nothing(sessions: sessionmaker[Session]) -> None:
    details = {FETCHED: "2026-01-01"}
    film = add_work(sessions, "Arrival", Medium.FILM, ids={"tmdb_movie": "1"}, details=details)

    report = refresh.refresh_work(sessions, [FakeTmdb([], error="HTTP 503")], film)

    assert (report.updated, report.skipped, report.warnings) == (0, 1, ["tmdb_movie: HTTP 503"])
    assert load(sessions, film)[0].details == details


def test_opening_a_stale_film_queues_one_refresh(
    app_client: TestClient, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[uuid.UUID, list[str]]] = []

    def fake_refresh(_: Any, __: Any, work_id: uuid.UUID, names: list[str]) -> dict[str, Any]:
        calls.append((work_id, names))
        return {}

    monkeypatch.setattr(refresh, "run_refresh", fake_refresh)
    stale = add_work(sessions, "Arrival", Medium.FILM, ids={"tmdb_movie": "329865"})
    fresh = add_work(
        sessions,
        "Dune",
        Medium.FILM,
        ids={"tmdb_movie": "438631"},
        details={FETCHED: date.today().isoformat()},
    )
    game = add_work(sessions, "Hades", Medium.GAME, ids={"steam": "1145360"})

    def open_entry(work_id: uuid.UUID) -> None:
        library = app_client.get("/api/library", params={"medium": "film"}).json()["groups"]
        items = [i for g in library for i in g["items"]]
        if not items or all(i["work_id"] != str(work_id) for i in items):
            games = app_client.get("/api/library", params={"medium": "game"}).json()["groups"]
            items = [i for g in games for i in g["items"]]
        entry = next(i["entry_id"] for i in items if i["work_id"] == str(work_id))
        assert app_client.get(f"/api/entries/{entry}").status_code == 200

    for work_id in (stale, stale, fresh, game):
        open_entry(work_id)
    app_client.app.state.jobs.wait_idle()

    assert calls == [(stale, ["tmdb_movie"])]  # once per server run, only the stale film


def test_library_rows_carry_the_film_directors(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    add_work(sessions, "Arrival", Medium.FILM, details={"directors": ["Denis Villeneuve"]})
    add_work(sessions, "Hades", Medium.GAME, details={"developers": ["Supergiant Games"]})

    def creators(medium: str) -> list[list[str]]:
        groups = app_client.get("/api/library", params={"medium": medium}).json()["groups"]
        return [item["creators"] for group in groups for item in group["items"]]

    assert creators("film") == [["Denis Villeneuve"]]
    assert creators("game") == [["Supergiant Games"]]


def test_an_unmatched_film_goes_to_review_with_its_medium(sessions: sessionmaker[Session]) -> None:
    film = add_work(sessions, "Nothing Like It", Medium.FILM, 2020)

    run_enrichment(sessions, [FakeTmdb([])], None, medium=Medium.FILM)

    with sessions() as db:
        [item] = list_review_items(db)
    assert item.payload == {
        "work_id": str(film),
        "title": "Nothing Like It",
        "year": 2020,
        "medium": "film",
    }


def test_a_film_with_another_director_is_not_accepted_and_titles_stay_the_query(
    sessions: sessionmaker[Session],
) -> None:
    # After stage 35: makers must agree when both are known; TMDB still searches by title.
    film = add_work(sessions, "Arrival", Medium.FILM, 2016, details={"directors": ["Someone Else"]})
    tmdb = FakeTmdb([arrival()])

    run_enrichment(sessions, [tmdb], None, medium=Medium.FILM)

    assert tmdb.searches == ["Arrival"]
    assert "tmdb_movie" not in load(sessions, film)[1]
