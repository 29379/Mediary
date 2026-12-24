"""The Filmweb import, and both film importers together: conflicts, re-runs, no site contact."""

import json
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from mediary.cli import main
from mediary.config import Settings
from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.imports import filmweb, letterboxd
from mediary.imports.filmweb import FilmwebError, parse_csv, read_csv, run_import
from mediary.imports.links import ImportLink
from mediary.imports.review import (
    ImportReviewItem,
    ReviewAction,
    ReviewKind,
    ReviewState,
    resolve,
)
from mediary.library.enums import Medium, Status
from mediary.library.models import Entry, EntrySession, ImportedScore, Work
from mediary.metadata.http import HttpClient, load_sources_settings

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
CSV = FIXTURES / "filmweb" / "filmweb.csv"
TMDB = FIXTURES / "metadata" / "tmdb"


def films_by_title(db: Session) -> dict[str, Entry]:
    entries = db.scalars(
        select(Entry)
        .join(Work)
        .where(Work.medium == Medium.FILM)
        .options(
            selectinload(Entry.work).selectinload(Work.external_ids),
            selectinload(Entry.sessions).selectinload(EntrySession.imported_scores),
        )
    )
    return {entry.work.original_title: entry for entry in entries}


def counts(db: Session) -> tuple[int, ...]:
    return tuple(
        db.scalar(select(func.count()).select_from(model)) or 0
        for model in (Work, Entry, EntrySession, ImportedScore, ImportLink, ImportReviewItem)
    )


def conflicts(db: Session) -> list[ImportReviewItem]:
    return list(
        db.scalars(select(ImportReviewItem).where(ImportReviewItem.kind == ReviewKind.CONFLICT))
    )


def letterboxd_zip(tmp_path: Path) -> Path:
    path = tmp_path / "letterboxd.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for file in sorted((FIXTURES / "letterboxd").rglob("*.csv")):
            archive.write(file, file.relative_to(FIXTURES / "letterboxd").as_posix())
    return path


# --- reading -------------------------------------------------------------------------------


def test_the_csv_is_read_by_header_names() -> None:
    rows = {row.key: row for row in read_csv(CSV)}

    arrival = rows["101"]
    assert (arrival.title, arrival.polish_title, arrival.year) == ("Arrival", "Nowy początek", 2016)
    assert (arrival.rating, arrival.rated_on, arrival.favourite) == (7, date(2020, 1, 4), False)
    assert rows["102"].favourite
    assert rows["103"].rating is None  # 0 = not rated
    assert rows["104"].polish_title is None  # the same as the original title
    assert rows["104"].rated_on == date(2020, 9, 13)  # a Unix timestamp


def test_other_header_names_and_a_semicolon_work() -> None:
    text = "Film_ID;Title_PL;Year;Rating;Timestamp;Favorite\n7;Miś;1981;9;13.09.2020;tak\n"

    [row] = parse_csv(text)

    assert (row.key, row.title, row.rating, row.rated_on, row.favourite) == (
        "7",
        "Miś",
        9,
        date(2020, 9, 13),
        True,
    )


def test_a_missing_column_is_a_clear_error() -> None:
    with pytest.raises(FilmwebError, match=r"no column for rating: user_rating / rating.*found"):
        parse_csv("id,pl_title,year\n1,Miś,1981\n")
    with pytest.raises(FilmwebError, match="polish_title or original_title"):
        parse_csv("id,user_rating\n1,7\n")


# --- importing -----------------------------------------------------------------------------


def test_a_7_of_10_is_3_5_stars_with_the_raw_score_kept(sessions: sessionmaker[Session]) -> None:
    report, new = run_import(sessions, read_csv(CSV))

    assert (report.read, report.created, report.skipped) == (4, 3, 1)
    assert report.counts["not rated"] == 1
    assert len(new[Medium.FILM]) == 3 and Medium.TV not in new
    with sessions() as db:
        films = films_by_title(db)
        [session] = films["Arrival"].sessions
        assert films["Arrival"].work.polish_title == "Nowy początek"
        assert (session.quality, session.enjoyment, session.unsplit) == (7, 7, True)
        assert (session.status, session.finish_date) == (Status.FINISHED, date(2020, 1, 4))
        [score] = session.imported_scores
        assert (score.source, score.value, score.scale_min, score.scale_max) == (
            "filmweb",
            7,
            1,
            10,
        )
        assert score.rated_on == date(2020, 1, 4)


def test_favourites_are_reported_not_added_to_the_hall_of_fame(
    sessions: sessionmaker[Session],
) -> None:
    report, _ = run_import(sessions, read_csv(CSV))

    assert report.counts["Filmweb favourites (not added to the hall of fame)"] == 2
    assert any("Shichinin no samurai, Miś" in warning for warning in report.warnings)
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(AllTimeItem)) == 0
        assert db.scalar(select(func.count()).select_from(PeriodFavourite)) == 0


def test_a_rerun_creates_nothing_and_a_dry_run_writes_nothing(
    sessions: sessionmaker[Session],
) -> None:
    rows = read_csv(CSV)
    dry, _ = run_import(sessions, rows, dry_run=True)
    with sessions() as db:
        assert counts(db) == (0, 0, 0, 0, 0, 0)
    assert dry.created == 3

    run_import(sessions, rows)
    with sessions() as db:
        before = counts(db)
    again, new = run_import(sessions, rows)

    assert (again.created, again.updated) == (0, 0)
    assert not any(new.values())
    with sessions() as db:
        assert counts(db) == before


def test_ratings_split_by_the_user_are_never_touched(sessions: sessionmaker[Session]) -> None:
    rows = read_csv(CSV)
    run_import(sessions, rows)
    with sessions.begin() as db:
        session = films_by_title(db)["Arrival"].sessions[0]
        session.quality, session.enjoyment, session.unsplit = 10, 6, False

    report, _ = run_import(sessions, rows)

    assert report.counts["your own ratings kept"] == 1
    with sessions() as db:
        session = films_by_title(db)["Arrival"].sessions[0]
        assert (session.quality, session.enjoyment) == (10, 6)


# --- both film importers -------------------------------------------------------------------


def test_letterboxd_and_filmweb_disagree_once_and_a_pick_is_applied(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    letterboxd.run_import(sessions, letterboxd.read_export(letterboxd_zip(tmp_path)))
    rows = read_csv(CSV)

    report, _ = run_import(sessions, rows)

    # Arrival: Letterboxd 4.5 ★ on its latest watch vs Filmweb 7/10 → one CONFLICT.
    assert report.counts["rating conflicts sent to review"] == 1
    assert report.counts["matched in the library by title"] == 1
    with sessions.begin() as db:
        [item] = conflicts(db)
        assert (item.importer, item.source_key) == ("filmweb", "101")
        assert [c["source"] for c in item.candidates] == ["letterboxd", "Filmweb"]
        assert [c["rating"] for c in item.candidates] == [9, 7]
        # The Filmweb score sits on the same SESSION as Letterboxd's (no extra watch).
        arrival = films_by_title(db)["Arrival"]
        assert len(arrival.sessions) == 2
        assert {s.source for s in arrival.sessions[1].imported_scores} == {"letterboxd", "filmweb"}
        resolve(item, ReviewAction.PICK, fields={"quality": 1, "enjoyment": 0})

    again, _ = run_import(sessions, rows)

    assert again.counts["review decisions applied"] == 1
    with sessions() as db:
        assert len(conflicts(db)) == 1
        latest = films_by_title(db)["Arrival"].sessions[1]
        assert (latest.quality, latest.enjoyment, latest.unsplit) == (7, 9, False)
    # A re-run of Letterboxd leaves the user's decision alone (no longer UNSPLIT).
    letterboxd.run_import(sessions, letterboxd.read_export(letterboxd_zip(tmp_path)))
    with sessions() as db:
        latest = films_by_title(db)["Arrival"].sessions[1]
        assert (latest.quality, latest.enjoyment) == (7, 9)
        assert conflicts(db)[0].state is ReviewState.PICKED


def test_only_tmdb_and_wikidata_are_asked(
    sessions: sessionmaker[Session],
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    hosts: list[str] = []

    def site(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        path = request.url.path
        if request.url.host == "api.themoviedb.org" and path == "/3/search/movie":
            return httpx.Response(200, json=json.loads((TMDB / "search_arrival.json").read_text()))
        if request.url.host == "api.themoviedb.org" and path == "/3/movie/329865":
            return httpx.Response(200, json=json.loads((TMDB / "movie_329865.json").read_text()))
        return httpx.Response(404)

    def client(data_dir: Path, **_: Any) -> HttpClient:
        return HttpClient(
            load_sources_settings(),
            tmp_path / "cache",
            transport=httpx.MockTransport(site),
            clock=lambda: 0.0,
            sleep=lambda _: None,
        )

    monkeypatch.setattr("mediary.imports.rated_rows.create_http_client", client)
    keyed = settings.model_copy(
        update={"keys": settings.keys.model_copy(update={"tmdb": "secret-tmdb-key"})}
    )
    path = tmp_path / "filmweb.csv"
    path.write_text(
        CSV.read_text("utf-8").splitlines()[0]
        + "\n"
        + "101,Nowy początek,Arrival,2016,7,2020-01-04,0\n",
        "utf-8",
    )

    report = filmweb.run_filmweb_import(sessions, keyed, path)

    assert report.created == 1
    assert hosts and "api.themoviedb.org" in hosts
    assert not [h for h in hosts if "letterboxd" in h or "filmweb" in h or "boxd.it" in h]
    with sessions() as db:
        work = films_by_title(db)["Arrival"].work
        assert {e.source: e.value for e in work.external_ids}["tmdb_movie"] == "329865"


def test_a_rerun_searches_again_for_films_left_without_ids(
    sessions: sessionmaker[Session],
) -> None:
    # After stage 35: a film the first run's search couldn't match gets its IDs later.
    run_import(sessions, read_csv(CSV))
    report, new_entries = run_import(
        sessions, read_csv(CSV), found={"101": {"tmdb_movie": "329865"}}
    )

    assert report.counts["earlier imports matched on a new search"] == 1
    assert [new.title for new in new_entries[Medium.FILM]] == ["Arrival"]
    with sessions() as db:
        work = films_by_title(db)["Arrival"].work
        assert {e.source: e.value for e in work.external_ids} == {"tmdb_movie": "329865"}


def test_cli_and_api(
    settings: Settings,
    sessions: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("MEDIARY_DATA_DIR", str(settings.data_dir))

    main(["import", "filmweb", str(CSV), "--dry-run"])

    assert "dry run: filmweb: read 4, created 3" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="no file at"):
        main(["import", "filmweb", str(settings.data_dir / "nope.csv")])


def test_api_job(
    app_client: TestClient, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(filmweb.importer, "search_new_works", lambda *a, **k: {})
    monkeypatch.setattr(filmweb.importer, "complete_with_sources", lambda *a, **k: None)

    response = app_client.post("/api/imports/filmweb", json={"path": str(CSV)})

    assert response.status_code == 202
    app_client.app.state.jobs.wait_idle()
    job = app_client.get(f"/api/jobs/{response.json()['job_id']}").json()
    assert (job["kind"], job["status"]) == ("import:filmweb", "succeeded")
    assert job["result"]["created"] == 3
    missing = app_client.post("/api/imports/filmweb", json={"path": "C:/nope.csv"})
    assert missing.status_code == 422


# --- TV shows (the filmweb-export series file) -----------------------------------------------

# filmweb-export's own header (as in a real export, 24/12/2026), one series and one film.
EXPORT_HEADER = (
    "movie_id,duration,url,poster_url,pl_title,original_title,year,title_type,title_sub_type,"
    "plot,genres,directors,countries,actors,global_rating,global_rating_count,"
    "global_rating_histogram,timestamp,favorite,user_rating"
)
SERIES_ROW = (
    '9001,50,u,p,Światła portu,Harbour Lights,2021,tv_show,serial_tv,x,"[]","[]","[]","[]",'
    '7.5,100,"{}",1600000000000,,8'
)
FILM_ROW = (
    '9002,120,u,p,Nowy początek,Arrival,2016,movie,film_cinema,x,"[]","[]","[]","[]",'
    '7.9,100,"{}",1578096000000,,7'
)


def export_csv(*rows: str) -> str:
    return "\n".join((EXPORT_HEADER, *rows)) + "\n"


def entries_of(db: Session, medium: Medium) -> dict[str, Entry]:
    entries = db.scalars(
        select(Entry)
        .join(Work)
        .where(Work.medium == medium)
        .options(selectinload(Entry.work), selectinload(Entry.sessions))
    )
    return {entry.work.original_title: entry for entry in entries}


def test_the_type_column_sorts_series_from_films() -> None:
    rows = {row.key: row for row in parse_csv(export_csv(SERIES_ROW, FILM_ROW))}

    assert rows["9001"].medium == Medium.TV
    assert (rows["9001"].title, rows["9001"].polish_title) == ("Harbour Lights", "Światła portu")
    assert rows["9001"].rating == 8
    assert rows["9002"].medium == Medium.FILM
    # A file without a type column (an older export, the fixture) is all films.
    assert {row.medium for row in read_csv(CSV)} == {Medium.FILM}


def test_series_become_tv_entries_and_films_stay_films(sessions: sessionmaker[Session]) -> None:
    rows = parse_csv(export_csv(SERIES_ROW, FILM_ROW))

    report, new = run_import(sessions, rows)

    assert (report.read, report.created) == (2, 2)
    assert [e.title for e in new[Medium.TV]] == ["Harbour Lights"]
    assert [e.title for e in new[Medium.FILM]] == ["Arrival"]
    with sessions() as db:
        [show] = entries_of(db, Medium.TV).values()
        assert show.work.polish_title == "Światła portu"
        [session] = show.sessions
        assert (session.quality, session.enjoyment, session.unsplit) == (8, 8, True)
        assert session.status == Status.FINISHED
        assert list(entries_of(db, Medium.FILM)) == ["Arrival"]
    again, _ = run_import(sessions, rows)
    assert (again.created, again.updated) == (0, 0)


def test_a_series_matches_a_tv_entry_never_a_film(sessions: sessionmaker[Session]) -> None:
    # A film of the same title and year is not the series.
    run_import(
        sessions,
        parse_csv(
            export_csv(FILM_ROW.replace("Arrival", "Harbour Lights").replace("2016", "2021"))
        ),
    )
    report, new = run_import(sessions, parse_csv(export_csv(SERIES_ROW)))

    assert report.created == 1 and len(new[Medium.TV]) == 1
    with sessions() as db:
        assert list(entries_of(db, Medium.TV)) == ["Harbour Lights"]
        assert list(entries_of(db, Medium.FILM)) == ["Harbour Lights"]


def test_a_series_is_searched_and_completed_as_tv(
    sessions: sessionmaker[Session],
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    paths: list[str] = []

    def site(request: httpx.Request) -> httpx.Response:
        paths.append(f"{request.url.host}{request.url.path}")
        path = request.url.path
        if request.url.host == "api.themoviedb.org" and path == "/3/search/tv":
            return httpx.Response(200, content=(TMDB / "search_tv_harbour.json").read_bytes())
        if request.url.host == "api.themoviedb.org" and path == "/3/tv/9999101":
            return httpx.Response(200, content=(TMDB / "tv_9999101.json").read_bytes())
        return httpx.Response(404)

    def client(data_dir: Path, **_: Any) -> HttpClient:
        return HttpClient(
            load_sources_settings(),
            tmp_path / "cache",
            transport=httpx.MockTransport(site),
            clock=lambda: 0.0,
            sleep=lambda _: None,
        )

    monkeypatch.setattr("mediary.imports.rated_rows.create_http_client", client)
    keyed = settings.model_copy(
        update={"keys": settings.keys.model_copy(update={"tmdb": "secret-tmdb-key"})}
    )
    path = tmp_path / "filmweb_tv_shows.csv"
    path.write_text(export_csv(SERIES_ROW), "utf-8")

    report = filmweb.run_filmweb_import(sessions, keyed, path)

    assert report.created == 1
    assert "api.themoviedb.org/3/search/tv" in paths
    assert "api.themoviedb.org/3/search/movie" not in paths
    with sessions() as db:
        work = entries_of(db, Medium.TV)["Harbour Lights"].work
        ids = {
            e.source: e.value
            for e in db.scalars(select(Work).where(Work.id == work.id)).one().external_ids
        }
        assert ids.get("tmdb_tv") == "9999101"
