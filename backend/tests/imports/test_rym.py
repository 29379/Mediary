"""The RYM import: both rating scales, detection, artist + title matching, ownership → COPIES /
WANT lines, reviews as Private notes, re-runs, the MusicBrainz artist check, CLI and API.

The fixtures are synthetic, laid out like the real export (checked 23/12/2026): the header's
stray spaces, HTML-escaped cells, ratings 0-10 with 0 = not rated, no review column."""

import json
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
from mediary.imports import rym
from mediary.imports.links import ImportLink
from mediary.imports.matching import load_match_settings
from mediary.imports.rated_rows import RowWork, rows_to_search, search_new_works
from mediary.imports.review import ImportReviewItem, ReviewKind, ReviewState, queue_review
from mediary.imports.rym import RymError, parse_csv, read_csv, run_import
from mediary.imports.rym.importer import row_work
from mediary.imports.rym.reader import detect_scale, load_rym_settings
from mediary.library.enums import CopyFormat, DatePrecision, Medium, Status
from mediary.library.models import (
    Copy,
    Entry,
    EntrySession,
    ImportedScore,
    Platform,
    WantLine,
    Work,
)
from mediary.library.seed import seed_platforms
from mediary.metadata.http import HttpClient, load_sources_settings

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
CSV = FIXTURES / "rym" / "rym_1_10.csv"
STARS = FIXTURES / "rym" / "rym_stars.csv"
MUSICBRAINZ = FIXTURES / "metadata" / "musicbrainz"
OK_COMPUTER = "b1392450-e666-3926-a536-22c65f834433"
AUTO = load_rym_settings().model_copy(update={"scale": "auto"})
STARS_SET = load_rym_settings().model_copy(update={"scale": "0.5-5"})


@pytest.fixture
def seeded(sessions: sessionmaker[Session]) -> sessionmaker[Session]:
    with sessions() as db:
        seed_platforms(db)
        db.commit()
    return sessions


def albums(db: Session) -> dict[str, Entry]:
    entries = db.scalars(
        select(Entry)
        .join(Work)
        .where(Work.medium == Medium.ALBUM)
        .options(
            selectinload(Entry.work).selectinload(Work.external_ids),
            selectinload(Entry.sessions).selectinload(EntrySession.imported_scores),
            selectinload(Entry.copies).selectinload(Copy.platform),
            selectinload(Entry.want_lines).selectinload(WantLine.platform),
        )
    )
    return {entry.work.original_title: entry for entry in entries}


def counts(db: Session) -> tuple[int, ...]:
    return tuple(
        db.scalar(select(func.count()).select_from(model)) or 0
        for model in (Work, Entry, EntrySession, ImportedScore, ImportLink, Copy, WantLine)
    )


def stars(entry: Entry) -> tuple[float | None, float | None, bool]:
    session = max(entry.sessions, key=lambda s: s.sequence)
    return (
        None if session.quality is None else session.quality / 2,
        None if session.enjoyment is None else session.enjoyment / 2,
        session.unsplit,
    )


def library_album(db: Session, title: str, year: int, artists: list[str]) -> Entry:
    entry = Entry(
        work=Work(
            medium=Medium.ALBUM,
            original_title=title,
            release_date=date(year, 1, 1),
            release_precision=DatePrecision.YEAR,
            details={"artists": artists},
        ),
        sessions=[EntrySession(sequence=1, status=Status.BACKLOG)],
    )
    db.add(entry)
    db.commit()
    return entry


# --- reading -------------------------------------------------------------------------------


def test_the_real_layout_is_read_with_unescaped_cells() -> None:
    parsed = read_csv(CSV)
    rows = {row.key: row for row in parsed.rows}

    assert (rows["1002"].artist, rows["1002"].title, rows["1002"].year) == (
        "The Beatles",
        "Abbey Road",
        1969,
    )
    assert rows["1004"].artist == "Simon & Garfunkel"
    assert rows["1006"].title == '"Awaken, My Love!"'
    assert rows["1003"].rating is None  # 0 = not rated
    assert (rows["1003"].ownership, rows["1003"].media_type) == (rym.reader.Ownership.WANTED, "LP")
    assert rows["1001"].ownership is None  # "n"
    assert parsed.scale.label == "1-10 (set in rym.toml)"


def test_the_scale_is_detected_from_the_ratings() -> None:
    assert detect_scale([8, 10, 7, 6]) == (1.0, 10.0)
    assert detect_scale([4, 5, 3.5, 3]) == (0.5, 5.0)
    assert detect_scale([4, 3]) == (0.5, 5.0)
    assert detect_scale([2.7]) == (1.0, 10.0)  # not a half step
    assert parse_csv(CSV.read_text("utf-8"), AUTO).scale.label == "1-10 (detected from the ratings)"
    assert parse_csv(STARS.read_text("utf-8"), AUTO).scale.label == (
        "0.5-5 (detected from the ratings)"
    )


def test_a_missing_column_is_a_clear_error() -> None:
    with pytest.raises(RymError, match="no column for rating: Rating"):
        parse_csv("RYM Album,Title\n1,A\n")


def test_malformed_ids_and_overlong_cells_are_skipped() -> None:
    header = CSV.read_text("utf-8").splitlines()[0]
    parsed = parse_csv(
        header
        + '\n"12a","","X","","","Bad id","2000","5","n","",""\n'
        + f'"77","","X","","","{"T" * 600}","2000","5","n","",""\n'
    )
    assert parsed.rows == []
    assert any("malformed RYM album id" in w for w in parsed.warnings)
    assert any("over 500 chars" in w for w in parsed.warnings)


# --- importing -----------------------------------------------------------------------------


def test_both_scales_import_to_the_same_stars(seeded: sessionmaker[Session]) -> None:
    run_import(seeded, parse_csv(CSV.read_text("utf-8"), AUTO))
    with seeded() as db:
        tens = {title: stars(entry) for title, entry in albums(db).items()}
        db.execute(ImportLink.__table__.delete())
        for model in (ImportedScore, Copy, WantLine, EntrySession, Entry, Work):
            db.execute(model.__table__.delete())
        db.commit()

    report, _ = run_import(seeded, parse_csv(STARS.read_text("utf-8"), AUTO))

    with seeded() as db:
        assert {title: stars(entry) for title, entry in albums(db).items()} == tens
    assert tens["OK Computer"] == (4.0, 4.0, True)  # 8 / 10 and 4.0 / 5 → 4★
    assert tens["Abbey Road"] == (5.0, 5.0, True)
    assert tens["Bookends"] == (3.5, 3.5, True)
    assert tens["Homogenic"] == (None, None, False)
    assert "rating scale 0.5-5 (detected from the ratings)" in report.counts


def test_a_rating_is_an_imported_score_on_a_finished_listen(
    seeded: sessionmaker[Session],
) -> None:
    report, new_entries = run_import(seeded, read_csv(CSV))

    assert (report.read, report.created, report.skipped) == (6, 5, 1)
    assert report.counts["not rated, owned or wanted"] == 1
    assert len(new_entries) == 5
    with seeded() as db:
        found = albums(db)
        assert "Nothing" not in found
        ok = found["OK Computer"]
        (session,) = ok.sessions
        assert session.status is Status.FINISHED
        assert session.finish_date is None and session.period_id is None
        (score,) = session.imported_scores
        assert (score.source, score.value, score.scale_max) == ("rym", 8, 10)
        # No SOURCE ID: the artist from the row is the Creator.
        assert ok.work.details == {"artists": ["Radiohead"]}
        homogenic = found["Homogenic"]
        assert [s.status for s in homogenic.sessions] == [Status.BACKLOG]


def test_ownership_becomes_copies_and_want_lines(seeded: sessionmaker[Session]) -> None:
    report, _ = run_import(seeded, read_csv(CSV))

    with seeded() as db:
        found = albums(db)
        (cd,) = found["Abbey Road"].copies
        assert (cd.platform.name, cd.format) == ("CD", CopyFormat.PHYSICAL)
        (vinyl,) = found["Homogenic"].want_lines
        assert (vinyl.platform.name, vinyl.format) == ("Vinyl", CopyFormat.PHYSICAL)
        (either,) = found["Bookends"].want_lines
        assert (either.platform.name, either.format) == ("Any platform", None)
        (mp3,) = found['"Awaken, My Love!"'].copies
        assert (mp3.platform.name, mp3.format) == ("Digital (music files)", CopyFormat.DIGITAL)
        added = db.scalars(select(Platform).where(Platform.name == "Digital (music files)")).one()
        assert added.media == ["album"]
        assert found["OK Computer"].copies == [] and found["OK Computer"].want_lines == []
    assert report.counts["copies added"] == 2
    assert report.counts["want lines added"] == 2
    # Seeded since the beta round (K.25): the importer finds it instead of adding it.
    assert "platform Digital (music files) added" not in report.counts


def test_a_rerun_creates_nothing_and_a_dry_run_writes_nothing(
    seeded: sessionmaker[Session],
) -> None:
    dry, _ = run_import(seeded, read_csv(CSV), dry_run=True)
    with seeded() as db:
        assert counts(db) == (0, 0, 0, 0, 0, 0, 0)
    assert dry.created == 5

    run_import(seeded, read_csv(CSV))
    with seeded() as db:
        before = counts(db)
        platforms = db.scalar(select(func.count()).select_from(Platform))

    again, new_entries = run_import(seeded, read_csv(CSV))

    assert (again.created, again.updated, new_entries) == (0, 0, [])
    with seeded() as db:
        assert counts(db) == before
        assert db.scalar(select(func.count()).select_from(Platform)) == platforms


def test_a_later_rating_lands_on_the_wanted_album(seeded: sessionmaker[Session]) -> None:
    run_import(seeded, read_csv(CSV))
    rated = CSV.read_text("utf-8").replace('"Homogenic","1997","0"', '"Homogenic","1997","9"')

    report, _ = run_import(seeded, parse_csv(rated))

    assert report.updated == 1
    with seeded() as db:
        homogenic = albums(db)["Homogenic"]
        assert [s.status for s in homogenic.sessions] == [Status.FINISHED]
        assert stars(homogenic) == (4.5, 4.5, True)
        assert len(homogenic.want_lines) == 1


def test_a_review_becomes_a_private_note_only_where_there_is_none(
    seeded: sessionmaker[Session],
) -> None:
    text = (
        "RYM Album,Last Name,Title,Release_Date,Rating,Ownership,Media Type,Review\n"
        '"1","Radiohead","OK Computer","1997","9","n","","Paranoid &amp; perfect."\n'
        '"2","Portishead","Dummy","1994","0","n","","Trip-hop."\n'
    )
    report, _ = run_import(seeded, parse_csv(text))

    with seeded() as db:
        found = albums(db)
        assert found["OK Computer"].sessions[0].note == "Paranoid & perfect."
        # A review alone still brings the album in, as a Backlog entry with the note.
        dummy = found["Dummy"].sessions[0]
        assert (dummy.status, dummy.note) == (Status.BACKLOG, "Trip-hop.")
        dummy.note = "My own words."
        db.commit()
    assert report.counts["notes added"] == 2

    run_import(seeded, parse_csv(text.replace("Trip-hop.", "Changed on RYM.")))

    with seeded() as db:
        assert albums(db)["Dummy"].sessions[0].note == "My own words."


def test_library_albums_match_on_artist_and_title(seeded: sessionmaker[Session]) -> None:
    with seeded() as db:
        ok_id = library_album(db, "OK Computer", 1997, ["Radiohead"]).id
        library_album(db, "Bookends", 1968, ["Simon & Garfunkel"])
        library_album(db, "Homogenic", 1997, ["Someone Else"])

    report, _ = run_import(seeded, read_csv(CSV))

    with seeded() as db:
        entries = db.scalars(
            select(Entry).join(Work).where(Work.original_title == "Homogenic")
        ).all()
        assert len(entries) == 2  # another artist's album of that title is not Björk's
        ok = db.get(Entry, ok_id)
        assert ok is not None and ok.sessions[0].status is Status.FINISHED
        assert db.scalar(select(func.count()).select_from(ImportReviewItem)) == 0
    assert report.counts["matched in the library by title"] == 2


def test_musicbrainz_is_searched_with_the_artist_and_its_hit_must_agree(
    seeded: sessionmaker[Session],
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    queries: list[str] = []

    def site(request: httpx.Request) -> httpx.Response:
        assert "rateyourmusic" not in request.url.host
        if request.url.host == "musicbrainz.org" and request.url.path == "/ws/2/release-group":
            queries.append(request.url.params["query"])
            data = json.loads((MUSICBRAINZ / "search_ok_computer.json").read_text("utf-8"))
            return httpx.Response(200, json=data)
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
    rows = [
        (RowWork(key="1", title="OK Computer", year=1997, creator="Radiohead"), ["1"]),
        (RowWork(key="2", title="OK Computer", year=1997, creator="Coldplay"), ["2"]),
    ]

    found = search_new_works(seeded, settings, "rym", Medium.ALBUM, rows)

    assert found == {"1": {"musicbrainz_release_group": OK_COMPUTER}}
    assert any("Radiohead" in q and "OK Computer" in q for q in queries)
    assert any("Coldplay" in q for q in queries)


def test_a_rerun_searches_again_for_albums_left_without_ids(
    seeded: sessionmaker[Session],
) -> None:
    # The first run's search failed (MusicBrainz unavailable): albums came in without IDs.
    run_import(seeded, read_csv(CSV))
    parsed = read_csv(CSV)
    keyed = [(row_work(row), [row.key]) for row in parsed.rows]
    pending = rows_to_search(seeded, "rym", Medium.ALBUM, keyed, load_match_settings())
    # The five linked albums without IDs, and the unlinked row (the importer filters it out).
    assert {row.key for row in pending} == {"1001", "1002", "1003", "1004", "1005", "1006"}

    found = {"1001": {"musicbrainz_release_group": OK_COMPUTER}}
    report, new_entries = run_import(seeded, parsed, found=found)

    assert report.counts["earlier imports matched on a new search"] == 1
    assert [new.title for new in new_entries] == ["OK Computer"]  # completed afterwards
    assert report.created == 0
    with seeded() as db:
        work = albums(db)["OK Computer"].work
        assert {e.source: e.value for e in work.external_ids} == {
            "musicbrainz_release_group": OK_COMPUTER
        }
        assert work.details == {}  # the row's artist makes way for MusicBrainz's names
    assert all(
        row.key != "1001"
        for row in rows_to_search(seeded, "rym", Medium.ALBUM, keyed, load_match_settings())
    )


def test_an_album_kept_unmatched_in_review_is_not_searched_again(
    seeded: sessionmaker[Session],
) -> None:
    run_import(seeded, read_csv(CSV))
    with seeded() as db:
        work_id = albums(db)["OK Computer"].work_id
        item = queue_review(
            db,
            importer="enrichment",
            kind=ReviewKind.MATCH,
            source_key=str(work_id),
            title="OK Computer",
            payload={},
            candidates=[],
        )
        item.state = ReviewState.UNMATCHED
        db.commit()

    found = {"1001": {"musicbrainz_release_group": OK_COMPUTER}}
    report, new_entries = run_import(seeded, read_csv(CSV), found=found)

    assert (new_entries, report.counts.get("earlier imports matched on a new search")) == ([], None)
    with seeded() as db:
        assert albums(db)["OK Computer"].work.external_ids == []


def test_cli_and_api(
    settings: Settings,
    seeded: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("MEDIARY_DATA_DIR", str(settings.data_dir))

    main(["import", "rym", str(CSV), "--dry-run"])

    assert "dry run: rym: read 6, created 5" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="no file at"):
        main(["import", "rym", str(settings.data_dir / "nope.csv")])


def test_api_job(
    app_client: TestClient, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rym.importer, "search_new_works", lambda *a, **k: {})
    monkeypatch.setattr(rym.importer, "complete_with_sources", lambda *a, **k: None)

    response = app_client.post("/api/imports/rym", json={"path": str(CSV)})

    assert response.status_code == 202
    app_client.app.state.jobs.wait_idle()
    job = app_client.get(f"/api/jobs/{response.json()['job_id']}").json()
    assert (job["kind"], job["status"]) == ("import:rym", "succeeded")
    assert job["result"]["created"] == 5
    missing = app_client.post("/api/imports/rym", json={"path": "C:/nope.csv"})
    assert missing.status_code == 422
