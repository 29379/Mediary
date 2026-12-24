"""The generic CSV import (stage 37): the documented example, scales, date precision, invalid
rows reported with their row numbers, idempotent re-runs keyed on (file id, row key), a MEDIUM
without SOURCES imported unmatched, ID matching, caps, CLI and API."""

from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from mediary.cli import main
from mediary.config import Settings
from mediary.config.settings import REPO_ROOT
from mediary.imports import generic_csv
from mediary.imports.generic_csv import (
    GenericCsvError,
    load_generic_csv_settings,
    parse_csv,
    parse_scale,
    read_csv,
    run_import,
)
from mediary.imports.links import ImportLink
from mediary.imports.review import ImportReviewItem
from mediary.library.enums import DatePrecision, Medium, Status
from mediary.library.models import (
    Entry,
    EntrySession,
    ImportedScore,
    Period,
    Work,
    WorkExternalId,
)
from mediary.library.seed import seed_periods

EXAMPLE = REPO_ROOT / "docs" / "generic_csv_example.csv"
STARS = parse_scale("0.5-5")
TEN = parse_scale("1-10")
HEADER = (
    "key,medium,title,original title,polish title,year,creator,length,ids,status,"
    "start,start precision,finish,finish precision,period,quality,enjoyment,note,priority\n"
)


@pytest.fixture
def seeded(sessions: sessionmaker[Session]) -> sessionmaker[Session]:
    with sessions() as db:
        seed_periods(db)
        db.commit()
    return sessions


def csv_text(*rows: str) -> str:
    return HEADER + "".join(f"{row}\n" for row in rows)


def entries(db: Session) -> dict[str, Entry]:
    found = db.scalars(
        select(Entry).options(
            selectinload(Entry.work).selectinload(Work.external_ids),
            selectinload(Entry.sessions).selectinload(EntrySession.imported_scores),
            selectinload(Entry.sessions).selectinload(EntrySession.period),
        )
    )
    return {entry.work.original_title: entry for entry in found}


def counts(db: Session) -> tuple[int, ...]:
    return tuple(
        db.scalar(select(func.count()).select_from(model)) or 0
        for model in (Work, Entry, EntrySession, ImportedScore, ImportLink, WorkExternalId)
    )


def latest(entry: Entry) -> EntrySession:
    return max(entry.sessions, key=lambda s: s.sequence)


def run(
    sessions: sessionmaker[Session],
    text: str,
    *,
    scale: generic_csv.Scale = STARS,
    file_id: str = "test",
    dry_run: bool = False,
) -> Any:
    report, _ = run_import(
        sessions, parse_csv(text, scale), file_id=file_id, scale=scale, dry_run=dry_run
    )
    return report


# --- the example and re-runs ------------------------------------------------------------------


def test_the_example_imports_without_errors_and_a_second_run_creates_nothing(
    seeded: sessionmaker[Session],
) -> None:
    parsed = read_csv(EXAMPLE, STARS)
    assert (len(parsed.rows), parsed.invalid, parsed.warnings) == (6, [], [])

    first, new_entries = run_import(seeded, parsed, file_id="example", scale=STARS)

    assert (first.read, first.created, first.warnings) == (6, 6, [])
    assert sum(len(found) for found in new_entries.values()) == 6
    with seeded() as db:
        before = counts(db)
        library = entries(db)
        wilds = latest(library["Outer Wilds"])
        assert (wilds.status, wilds.quality, wilds.unsplit) == (Status.FINISHED, 10, True)
        assert (wilds.start_date, wilds.start_precision) == (date(2023, 3, 1), DatePrecision.MONTH)
        assert wilds.period is not None and wilds.period.name == "2023"
        assert wilds.note == "A solar system in a time loop."
        hobbit = library["The Hobbit"]
        assert hobbit.work.polish_title == "Hobbit, czyli tam i z powrotem"
        assert {(i.source, i.value) for i in hobbit.work.external_ids} == {
            ("openlibrary", "OL27482W")
        }
        assert (latest(hobbit).quality, latest(hobbit).enjoyment) == (8, 9)
        assert latest(hobbit).unsplit is False
        solaris = library["Solaris"]
        assert (solaris.priority, solaris.work.length, latest(solaris).status) == (
            3,
            204,
            Status.BACKLOG,
        )
        assert solaris.work.details == {"authors": ["Stanisław Lem"]}
        matrix = latest(library["The Matrix"])
        assert matrix.period is not None and matrix.period.name == "2016-2021"
        assert latest(library["OK Computer"]).status is Status.IN_PROGRESS
        assert library["Twin Peaks"].work.medium is Medium.TV

    second, again = run_import(seeded, read_csv(EXAMPLE, STARS), file_id="example", scale=STARS)

    assert (second.created, second.updated, second.skipped) == (0, 0, 6)
    assert sum(len(found) for found in again.values()) == 0
    with seeded() as db:
        assert counts(db) == before


def test_a_dry_run_writes_nothing(seeded: sessionmaker[Session]) -> None:
    report = run(seeded, EXAMPLE.read_text("utf-8"), file_id="example", dry_run=True)

    assert (report.dry_run, report.created) == (True, 6)
    with seeded() as db:
        assert counts(db) == (0, 0, 0, 0, 0, 0)


def test_another_file_id_is_another_file(seeded: sessionmaker[Session]) -> None:
    text = csv_text(",book,Dune,,,1965,,,,finished,,,,,,4,,,")
    run(seeded, text, file_id="one")

    report = run(seeded, text, file_id="two")

    assert (report.created, report.counts.get("matched in the library by title")) == (1, 1)
    with seeded() as db:
        assert counts(db)[:2] == (1, 1)  # the same WORK and ENTRY, linked under both files


def test_a_backlog_row_on_a_played_entry_queues_one_replay(seeded: sessionmaker[Session]) -> None:
    # K.29 (beta round): the row used to land on the played SESSION, so no replay was queued.
    run(seeded, csv_text(",book,Dune,,,1965,,,,finished,,,,,,4,,,"), file_id="read")
    queue = csv_text(",book,Dune,,,1965,,,,backlog,,,,,,,,,")

    run(seeded, queue, file_id="again")
    second = run(seeded, queue, file_id="again")

    assert (second.created, second.counts.get("sessions added")) == (0, None)
    with seeded() as db:
        dune = entries(db)["Dune"]
        assert [s.status for s in sorted(dune.sessions, key=lambda s: s.sequence)] == [
            Status.FINISHED,
            Status.BACKLOG,
        ]


def test_rows_without_a_key_are_counted_in_the_report(seeded: sessionmaker[Session]) -> None:
    # K.29: such a row is known by medium + title + year, so a title edit makes a new row.
    report = run(
        seeded, csv_text(",book,Dune,,,1965,,,,,,,,,,,,,", "k1,book,Emma,,,1815,,,,,,,,,,,,,")
    )

    assert report.counts[generic_csv.importer.UNKEYED] == 1
    assert report.warnings == []


# --- scales, dates, ratings -------------------------------------------------------------------


def test_a_1_10_file_stores_7_as_3_5_stars(seeded: sessionmaker[Session]) -> None:
    report = run(seeded, csv_text(",film,Heat,,,1995,,,,,,,,,,7,,,"), scale=TEN)

    assert report.counts["rating scale 1-10"] == 1
    with seeded() as db:
        session = latest(entries(db)["Heat"])
        assert (session.quality, session.enjoyment, session.unsplit) == (7, 7, True)
        assert session.status is Status.FINISHED
        score = session.imported_scores[0]
        assert (score.source, score.value, score.scale_min, score.scale_max) == (
            "csv",
            7,
            1,
            10,
        )


def test_scales_convert_to_half_stars() -> None:
    assert parse_scale("1-100") == generic_csv.Scale(1, 100)
    with pytest.raises(GenericCsvError, match="unknown rating scale"):
        parse_scale("0-7")


def test_dates_keep_their_precision(seeded: sessionmaker[Session]) -> None:
    run(
        seeded,
        csv_text(
            ",game,Hades,,,2020,,,,finished,2023-05-14,month,2023,,,,,,",
            ",game,Celeste,,,2018,,,,dropped,,,,,2023,,,,",
        ),
    )

    with seeded() as db:
        library = entries(db)
        hades = latest(library["Hades"])
        assert (hades.start_date, hades.start_precision) == (date(2023, 5, 1), DatePrecision.MONTH)
        assert (hades.finish_date, hades.finish_precision) == (date(2023, 1, 1), DatePrecision.YEAR)
        assert hades.period is not None and hades.period.name == "2023"
        celeste = latest(library["Celeste"])
        assert celeste.status is Status.DROPPED and celeste.finish_date is None
        assert celeste.period is not None and celeste.period.name == "2023"
        assert db.scalar(select(func.count()).where(Period.name == "2023")) == 1


def test_a_different_unsplit_score_on_a_rerun_is_a_conflict(
    seeded: sessionmaker[Session],
) -> None:
    run(seeded, csv_text("k1,film,Heat,,,1995,,,,,,,,,,4,,,"))

    report = run(seeded, csv_text("k1,film,Heat,,,1995,,,,,,,,,,2,,,"))

    assert report.counts["rating conflicts sent to review"] == 1
    with seeded() as db:
        item = db.scalars(select(ImportReviewItem)).one()
        assert (item.importer, item.payload["medium"]) == ("csv", "film")
        assert latest(entries(db)["Heat"]).quality == 8


# --- invalid rows ----------------------------------------------------------------------------


def test_invalid_rows_are_reported_with_their_row_number_and_skipped(
    seeded: sessionmaker[Session],
) -> None:
    text = csv_text(
        ",game,Good,,,2020,,,,finished,,,2021-01-02,week,,,,,",  # row 2: bad precision
        ",game,Off scale,,,2020,,,,,,,,,,6,,,",  # row 3: 6 on 0.5-5
        ",game,Bad id,,,2020,,,steam:abc,,,,,,,,,,",  # row 4
        ",game,Unknown source,,,2020,,,myspace:1,,,,,,,,,,",  # row 5
        ",game,Dated backlog,,,2020,,,,backlog,2021,,,,,,,,",  # row 6
        ",game,Backwards,,,2020,,,,finished,2022,,2021,,,,,,",  # row 7
        ",game,Too fine,,,2020,,,,finished,,,2021,day,,,,,",  # row 8
        ",comic,Wrong medium,,,2020,,,,,,,,,,,,,",  # row 9
        ",game,Fine,,,2020,,,,,,,,,,,,,",  # row 10
        ",game,Fine,,,2020,,,,,,,,,,,,,",  # row 11: the same key again
    )

    report = run(seeded, text)

    reasons = {w.split(":")[0]: w for w in report.warnings}
    assert "row 2 (Good)" in reasons and "week" in reasons["row 2 (Good)"]
    assert "off the 0.5-5 scale" in reasons["row 3 (Off scale)"]
    assert "invalid steam ID" in reasons["row 4 (Bad id)"]
    assert "unknown external ID source" in reasons["row 5 (Unknown source)"]
    assert "backlog row" in reasons["row 6 (Dated backlog)"]
    assert "before start" in reasons["row 7 (Backwards)"]
    assert "too coarse" in reasons["row 8 (Too fine)"]
    assert "medium" in reasons["row 9 (Wrong medium)"]
    assert "repeats" in reasons["row 11 (Fine)"]
    assert (report.read, report.created, report.skipped) == (10, 1, 9)
    assert report.counts["invalid rows skipped"] == 9
    with seeded() as db:
        assert list(entries(db)) == ["Fine"]


def test_caps_refuse_big_files_and_skip_long_cells() -> None:
    settings = load_generic_csv_settings().model_copy(update={"max_rows": 2})
    long_title = "x" * 501

    with pytest.raises(GenericCsvError, match="more than 2 rows"):
        parse_csv(csv_text(*[f",game,G{n},,,,,,,,,,,,,,,,," for n in range(3)]), STARS, settings)
    parsed = parse_csv(csv_text(f",game,{long_title},,,,,,,,,,,,,,,,"), STARS)
    assert "longer than 500" in parsed.invalid[0].reason
    with pytest.raises(GenericCsvError, match="no column for medium"):
        parse_csv("title\nHeat\n", STARS)
    assert "columns ignored" in parse_csv("medium;title;shelf\nfilm;Heat;x\n", STARS).warnings[0]


# --- matching --------------------------------------------------------------------------------


def test_a_medium_without_sources_is_imported_unmatched_and_not_sent_to_review(
    seeded: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Every MEDIUM has SOURCES since stage 38 (TV); the path stays for a MEDIUM added later.
    monkeypatch.setattr(generic_csv.importer, "SOURCE_MEDIA", frozenset(Medium) - {Medium.TV})
    report = run(seeded, csv_text(",tv,Dark,,,2017,,,tvmaze:17861,finished,,,,,,4,,,"))

    assert [
        (row.title, "no metadata sources for tv" in row.reason) for row in report.unmatched
    ] == [("Dark", True)]
    with seeded() as db:
        assert db.scalar(select(func.count()).select_from(ImportReviewItem)) == 0
        work = entries(db)["Dark"].work
        assert [(i.source, i.value) for i in work.external_ids] == [("tvmaze", "17861")]


def test_a_library_work_owning_a_row_id_is_matched_first_and_gets_missing_ids(
    seeded: sessionmaker[Session],
) -> None:
    with seeded() as db:
        db.add(
            Entry(
                work=Work(
                    medium=Medium.GAME,
                    original_title="Wilds",
                    external_ids=[WorkExternalId(source="steam", value="753640")],
                ),
                sessions=[EntrySession(sequence=1, status=Status.BACKLOG)],
            )
        )
        db.commit()

    report = run(
        seeded, csv_text(",game,Outer Wilds,,,2019,,,steam:753640;wikidata:Q55245009,,,,,,,,,,")
    )

    assert report.counts["matched in the library by a CSV id"] == 1
    assert report.counts["external IDs added"] == 1
    with seeded() as db:
        assert list(entries(db)) == ["Wilds"]


def test_rows_with_ids_are_not_searched_and_new_entries_are_completed(
    settings: Settings, seeded: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    path = settings.data_dir.parent / "list.csv"
    path.write_text(
        csv_text(
            ",film,Heat,,,1995,,,tmdb_movie:949,,,,,,,,,,",
            ",film,Ronin,,,1998,,,,,,,,,,,,,",
            ",tv,Dark,,,2017,,,,,,,,,,,,,",
        ),
        encoding="utf-8",
    )
    searched: list[str] = []
    completed: list[tuple[Medium, list[str]]] = []

    def search(
        _s: Any, _st: Any, _i: str, medium: Medium, rows: Sequence[Any], *_: Any
    ) -> Mapping[str, Mapping[str, str]]:
        searched.extend(f"{medium}:{row.title}" for row, _ in rows)
        return {rows[0][0].key: {"tmdb_movie": "8195"}}

    def complete(_s: Any, _st: Any, medium: Medium, _r: Any, new: Sequence[Any], *_: Any) -> None:
        completed.append((medium, [entry.title for entry in new]))

    monkeypatch.setattr(generic_csv.importer, "search_new_works", search)
    monkeypatch.setattr(generic_csv.importer, "complete_with_sources", complete)

    report = generic_csv.run_csv_import(seeded, settings, path, file_id="list")

    assert searched == ["film:Ronin", "tv:Dark"]
    assert completed == [(Medium.FILM, ["Heat", "Ronin"]), (Medium.TV, ["Dark"])]
    assert report.created == 3
    assert report.counts["TV shows added to the library"] == 1
    with seeded() as db:
        ronin = entries(db)["Ronin"].work
        assert [(i.source, i.value) for i in ronin.external_ids] == [("tmdb_movie", "8195")]


# --- CLI and API -----------------------------------------------------------------------------


def test_cli(
    settings: Settings,
    seeded: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("MEDIARY_DATA_DIR", str(settings.data_dir))

    main(["import", "csv", str(EXAMPLE), "--file-id", "example", "--dry-run"])

    out = capsys.readouterr().out
    assert "dry run: csv: read 6, created 6" in out
    assert "unmatched 0" in out  # TV has SOURCES since stage 38
    with pytest.raises(SystemExit, match="invalid file id"):
        main(["import", "csv", str(EXAMPLE), "--file-id", "a b"])


def test_api_job_and_its_422s(
    app_client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(generic_csv.importer, "search_new_works", lambda *a, **k: {})
    monkeypatch.setattr(generic_csv.importer, "complete_with_sources", lambda *a, **k: None)
    path = settings.data_dir.parent / "list.csv"
    path.write_text(EXAMPLE.read_text("utf-8"), encoding="utf-8")

    response = app_client.post(
        "/api/imports/csv", json={"path": str(path), "file_id": "example", "dry_run": True}
    )

    assert response.status_code == 202
    app_client.app.state.jobs.wait_idle()
    job = app_client.get(f"/api/jobs/{response.json()['job_id']}").json()
    assert (job["kind"], job["status"]) == ("import:csv", "succeeded")
    assert (job["result"]["dry_run"], job["result"]["created"]) == (True, 6)
    outside = app_client.post(
        "/api/imports/csv", json={"path": str(REPO_ROOT / "README.md"), "file_id": "x"}
    )
    bad_id = app_client.post("/api/imports/csv", json={"path": str(path), "file_id": "../x"})
    bad_scale = app_client.post(
        "/api/imports/csv", json={"path": str(path), "file_id": "x", "scale": "0-3"}
    )
    assert [r.status_code for r in (outside, bad_id, bad_scale)] == [422, 422, 422]
    assert "import" in outside.json()["detail"]


def test_read_csv_refuses_a_missing_or_oversized_file(tmp_path: Path) -> None:
    with pytest.raises(GenericCsvError, match="no file at"):
        read_csv(tmp_path / "nope.csv", STARS)
    big = tmp_path / "big.csv"
    big.write_text(HEADER, encoding="utf-8")
    small = load_generic_csv_settings().model_copy(update={"max_file_bytes": 10})
    with pytest.raises(GenericCsvError, match="larger than"):
        read_csv(big, STARS, small)
