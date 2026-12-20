"""The Letterboxd import: reading the export, sessions per watch, notes, re-runs, dry runs."""

import uuid
import zipfile
from collections.abc import Mapping
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from mediary.cli import main
from mediary.config import Settings
from mediary.imports import letterboxd
from mediary.imports.letterboxd import LetterboxdError, read_export, run_import
from mediary.imports.letterboxd.reader import parse_export
from mediary.imports.links import ImportLink
from mediary.imports.rated_rows import NewEntry
from mediary.imports.report import ImportReport
from mediary.library.enums import DatePrecision, Medium, Status
from mediary.library.models import Entry, EntrySession, ImportedScore, Work, WorkExternalId
from mediary.library.seed import seed_periods

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "letterboxd"


def export_zip(tmp_path: Path, replace: Mapping[str, str] | None = None) -> Path:
    """The synthetic export as Letterboxd ships it: CSVs at the top, sub-lists in folders."""
    path = tmp_path / "letterboxd-someone-2026-12-20.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for file in sorted(FIXTURES.rglob("*.csv")):
            name = file.relative_to(FIXTURES).as_posix()
            archive.writestr(name, (replace or {}).get(name, file.read_text("utf-8")))
    return path


def films_by_title(db: Session) -> dict[str, Entry]:
    entries = db.scalars(
        select(Entry)
        .join(Work)
        .where(Work.medium == Medium.FILM)
        .options(
            selectinload(Entry.work),
            selectinload(Entry.sessions).selectinload(EntrySession.imported_scores),
        )
    )
    return {entry.work.original_title: entry for entry in entries}


def counts(db: Session) -> tuple[int, ...]:
    return tuple(
        db.scalar(select(func.count()).select_from(model)) or 0
        for model in (Work, Entry, EntrySession, ImportedScore, ImportLink)
    )


def test_the_export_is_read_into_films(tmp_path: Path) -> None:
    films = {film.title: film for film in read_export(export_zip(tmp_path))}

    assert sorted(films) == ["Arrival", "Dune: Part Two", "Heat", "Paddington 2", "Seven Samurai"]
    arrival = films["Arrival"]
    assert arrival.key == "https://boxd.it/aaa1"  # the film's URI, not a diary row's
    assert (arrival.rating, arrival.rated_on) == (4.5, date(2020, 1, 5))
    assert [(w.watched_on, w.rating, w.rewatch) for w in arrival.diary] == [
        (date(2020, 1, 4), 4.0, False),
        (date(2023, 2, 10), 4.5, True),
    ]
    assert arrival.diary[1].review == "Better the second time, by far."
    assert films["Paddington 2"].review == "Pure joy."  # no diary row to join
    assert films["Dune: Part Two"].watchlist and not films["Dune: Part Two"].watched
    assert "Cats" not in films  # deleted/diary.csv is a sub-list, not the diary


def test_an_unpacked_folder_reads_the_same(tmp_path: Path) -> None:
    assert len(read_export(FIXTURES)) == len(read_export(export_zip(tmp_path)))


def test_a_missing_header_is_a_clear_error(tmp_path: Path) -> None:
    diary = (FIXTURES / "diary.csv").read_text("utf-8").replace("Watched Date", "Watch Day")
    path = export_zip(tmp_path, {"diary.csv": diary})

    with pytest.raises(LetterboxdError, match=r"diary\.csv: no column 'Watched Date'.*Watch Day"):
        read_export(path)


def test_not_an_export_is_an_error(tmp_path: Path) -> None:
    other = tmp_path / "other.zip"
    with zipfile.ZipFile(other, "w") as archive:
        archive.writestr("notes.txt", "hello")
    with pytest.raises(LetterboxdError, match="no Letterboxd files"):
        read_export(other)
    with pytest.raises(LetterboxdError, match="not a ZIP"):
        read_export(FIXTURES / "watched.csv")


def test_films_sessions_ratings_and_notes(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    with sessions.begin() as db:
        seed_periods(db)

    report, new = run_import(sessions, read_export(export_zip(tmp_path)))

    assert (report.read, report.created, report.updated, report.skipped) == (5, 5, 0, 0)
    assert report.counts["films added to the library"] == 5
    assert len(new) == 5
    with sessions() as db:
        films = films_by_title(db)
        # A diary rewatch is a second SESSION, each finished on its Watched Date.
        first, rewatch = films["Arrival"].sessions
        assert (first.status, first.finish_date, first.finish_precision) == (
            Status.FINISHED,
            date(2020, 1, 4),
            DatePrecision.DAY,
        )
        assert first.period is not None and first.period.name == "2016-2021"
        assert (first.quality, first.enjoyment, first.unsplit) == (8, 8, True)
        assert rewatch.finish_date == date(2023, 2, 10)
        assert rewatch.period is not None and rewatch.period.name == "2023"
        # The current rating (ratings.csv) is the latest watch's; the review is its note.
        assert (rewatch.quality, rewatch.enjoyment) == (9, 9)
        assert rewatch.note == "Better the second time, by far."
        [score] = rewatch.imported_scores
        assert (score.source, score.value, score.scale_min, score.scale_max) == (
            "letterboxd",
            4.5,
            0.5,
            5,
        )
        # Watched without a diary row: one undated finished SESSION with the rating and note.
        [paddington] = films["Paddington 2"].sessions
        assert (paddington.status, paddington.finish_date) == (Status.FINISHED, None)
        assert (paddington.quality, paddington.note) == (10, "Pure joy.")
        # A first diary row that is already a rewatch: the earlier watch is a SESSION too.
        earlier, heat = films["Heat"].sessions
        assert (earlier.status, earlier.finish_date) == (Status.FINISHED, None)
        assert heat.finish_date == date(2022, 6, 9)
        assert heat.quality is None
        # The watchlist is Backlog.
        [dune] = films["Dune: Part Two"].sessions
        assert dune.status is Status.BACKLOG
        assert films["Arrival"].work.release_date == date(2016, 1, 1)


def test_a_rerun_creates_nothing(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    films = read_export(export_zip(tmp_path))
    run_import(sessions, films)
    with sessions() as db:
        before = counts(db)

    again, new = run_import(sessions, films)

    assert (again.read, again.created, again.updated, again.skipped) == (5, 0, 0, 5)
    assert new == []
    with sessions() as db:
        assert counts(db) == before


def test_a_dry_run_writes_nothing(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    report, new = run_import(sessions, read_export(export_zip(tmp_path)), dry_run=True)

    assert report.dry_run and report.created == 5
    assert new == []
    with sessions() as db:
        assert counts(db) == (0, 0, 0, 0, 0)


def test_a_film_already_in_the_library_is_matched_by_title(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    with sessions.begin() as db:
        work = Work(
            medium=Medium.FILM,
            original_title="Arrival",
            release_date=date(2016, 1, 1),
            release_precision=DatePrecision.YEAR,
        )
        db.add(Entry(work=work, sessions=[EntrySession(sequence=1, status=Status.BACKLOG)]))

    report, new = run_import(sessions, read_export(export_zip(tmp_path)))

    assert report.counts["matched in the library by title"] == 1
    assert "Arrival" not in [entry.title for entry in new]
    with sessions() as db:
        # Its blank Backlog SESSION became the first watch; the rewatch was added.
        assert len(films_by_title(db)["Arrival"].sessions) == 2


def test_a_film_found_by_a_source_id_joins_its_library_work(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    with sessions.begin() as db:
        work = Work(medium=Medium.FILM, original_title="Shichinin no samurai")
        work.external_ids.append(WorkExternalId(source="tmdb_movie", value="346"))
        db.add(Entry(work=work, sessions=[EntrySession(sequence=1, status=Status.BACKLOG)]))
    films = read_export(export_zip(tmp_path))
    seven = next(film for film in films if film.title == "Seven Samurai")

    report, _ = run_import(sessions, films, found={seven.key: {"tmdb_movie": "346"}})

    assert report.counts["matched in the library by a source id"] == 1
    with sessions() as db:
        library = films_by_title(db)
        assert "Seven Samurai" not in library
        [session] = library["Shichinin no samurai"].sessions
        assert (session.status, session.quality) == (Status.FINISHED, 8)


def test_watched_later_uses_the_watchlist_session(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    run_import(sessions, read_export(export_zip(tmp_path)))
    watched = (FIXTURES / "watched.csv").read_text("utf-8") + (
        "2024-05-01,Dune: Part Two,2024,https://boxd.it/aaa4\r\n"
    )

    run_import(sessions, read_export(export_zip(tmp_path, {"watched.csv": watched})))

    with sessions() as db:
        [dune] = films_by_title(db)["Dune: Part Two"].sessions
        assert dune.status is Status.FINISHED


def test_a_review_never_replaces_your_note(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    films = read_export(export_zip(tmp_path))
    run_import(sessions, films)
    with sessions.begin() as db:
        films_by_title(db)["Paddington 2"].sessions[0].note = "My own words."

    report, _ = run_import(sessions, films)

    assert report.counts["your own notes kept"] == 1
    with sessions() as db:
        assert films_by_title(db)["Paddington 2"].sessions[0].note == "My own words."


def test_parse_ignores_rows_without_a_name() -> None:
    texts = {"watched": "Date,Name,Year,Letterboxd URI\r\n2020-01-01,,2020,https://boxd.it/z\r\n"}
    assert parse_export(texts) == []


def no_completion(
    sessions: sessionmaker[Session],
    settings: Settings,
    medium: Medium,
    report: ImportReport,
    new_entries: list[NewEntry],
    progress: object = None,
) -> None:
    report.count("completion skipped in tests", len(new_entries))


def test_cli(
    settings: Settings,
    sessions: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("MEDIARY_DATA_DIR", str(settings.data_dir))

    main(["import", "letterboxd", str(export_zip(tmp_path)), "--dry-run"])

    assert "dry run: letterboxd: read 5, created 5" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="no file or folder"):
        main(["import", "letterboxd", str(tmp_path / "nope.zip")])


def test_api_job(
    app_client: TestClient,
    sessions: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(letterboxd.importer, "complete_with_sources", no_completion)
    monkeypatch.setattr(letterboxd.importer, "search_new_works", lambda *a, **k: {})
    body = {"path": str(export_zip(tmp_path))}

    response = app_client.post("/api/imports/letterboxd", json=body)

    assert response.status_code == 202
    app_client.app.state.jobs.wait_idle()
    job = app_client.get(f"/api/jobs/{response.json()['job_id']}").json()
    assert (job["kind"], job["status"]) == ("import:letterboxd", "succeeded")
    assert job["result"]["created"] == 5
    assert job["result"]["counts"]["completion skipped in tests"] == 5
    with sessions() as db:
        assert isinstance(films_by_title(db)["Arrival"].id, uuid.UUID)
    missing = app_client.post("/api/imports/letterboxd", json={"path": "C:/nope.zip"})
    assert missing.status_code == 422
