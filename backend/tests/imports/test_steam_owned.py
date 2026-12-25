"""The Steam owned-games import over the recorded-format response (no network)."""

import json
import uuid
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from mediary.cli import main
from mediary.config import Settings
from mediary.covers.enums import CropMethod
from mediary.covers.models import Cover
from mediary.imports.matching import load_match_settings
from mediary.imports.report import ImportReport
from mediary.imports.review import ImportReviewItem, ReviewAction, resolve
from mediary.imports.steam_owned import (
    IMPORTER,
    NewSteamEntry,
    SteamImportResult,
    complete_new_entries,
    merge_target,
    raised_progress,
    run_import,
)
from mediary.library import service
from mediary.library.enums import CopyFormat, DatePrecision, Medium, Status
from mediary.library.models import Copy, Entry, Work, WorkExternalId
from mediary.library.rules import new_entry
from mediary.metadata.steam_owned import OwnedGame, parse_owned_games

FIXTURE = (
    Path(__file__).resolve().parents[1] / "fixtures" / "metadata" / "steam" / "owned_games.json"
)


def owned_games() -> list[OwnedGame]:
    return parse_owned_games(json.loads(FIXTURE.read_text("utf-8")))


def add_game(
    sessions: sessionmaker[Session],
    title: str,
    ids: Mapping[str, str],
    *,
    progress: float | None = None,
    year: int | None = None,
) -> uuid.UUID:
    with sessions.begin() as db:
        work = Work(
            medium=Medium.GAME,
            original_title=title,
            release_date=date(year, 1, 1) if year else None,
            release_precision=DatePrecision.YEAR if year else DatePrecision.UNKNOWN,
            external_ids=[WorkExternalId(source=s, value=v) for s, v in ids.items()],
        )
        entry = new_entry(work)
        entry.sessions[0].progress = progress
        db.add(entry)
        db.flush()
        return work.id


def entry_of(db: Session, work_id: uuid.UUID) -> Entry:
    entry = db.scalar(
        select(Entry)
        .where(Entry.work_id == work_id)
        .options(
            selectinload(Entry.sessions),
            selectinload(Entry.copies).selectinload(Copy.platform),
            selectinload(Entry.work).selectinload(Work.external_ids),
        )
    )
    assert entry is not None
    return entry


def work_by_steam(db: Session, app_id: str) -> uuid.UUID | None:
    return db.scalar(
        select(WorkExternalId.work_id).where(
            WorkExternalId.source == "steam", WorkExternalId.value == app_id
        )
    )


def count(db: Session, model: type[Any]) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def review_item(db: Session, app_id: str) -> ImportReviewItem:
    item = db.scalar(
        select(ImportReviewItem).where(
            ImportReviewItem.importer == IMPORTER, ImportReviewItem.source_key == app_id
        )
    )
    assert item is not None
    return item


@pytest.fixture
def library(sessions: sessionmaker[Session]) -> dict[str, uuid.UUID]:
    """Outer Wilds and Hollow Knight known by Steam ID; "Hades Deluxe" only by RAWG slug (a
    similar title, not the same one: an exact title would join it without review, stage 46)."""
    return {
        "outer": add_game(sessions, "Outer Wilds", {"steam": "753640"}, progress=5.0),
        "hollow": add_game(sessions, "Hollow Knight", {"steam": "367520"}, progress=40.0),
        "hades": add_game(sessions, "Hades Deluxe", {"rawg": "hades"}, year=2020),
    }


# --- pure rules ------------------------------------------------------------------------


def test_progress_is_only_ever_raised() -> None:
    assert raised_progress(None, 30.5) == 30.5
    assert raised_progress(5.0, 30.5) == 30.5
    assert raised_progress(40.0, 0.8) is None
    assert raised_progress(30.5, 30.5) is None
    assert raised_progress(None, 0.0) is None


def test_merge_target_reads_a_work_id_or_a_shared_external_id() -> None:
    own, other = uuid.uuid4(), uuid.uuid4()
    index = {("rawg", "hades"): other, ("steam", "1"): own}

    assert merge_target({"work_id": str(other)}, index, own) == other
    assert merge_target({"work_id": str(own)}, index, own) is None
    assert merge_target({"external_ids": {"rawg": "hades"}}, index, own) == other
    assert merge_target({"external_ids": {"steam": "1"}}, index, own) is None
    assert merge_target({"external_ids": {"wikidata": "Q1"}}, index, own) is None
    assert merge_target(None, index, own) is None


# --- the import ------------------------------------------------------------------------


def test_known_games_get_a_steam_copy_and_their_playtime(
    sessions: sessionmaker[Session], library: dict[str, uuid.UUID]
) -> None:
    result = run_import(sessions, owned_games())

    with sessions() as db:
        outer = entry_of(db, library["outer"])
        hollow = entry_of(db, library["hollow"])
        assert [(c.platform.name, c.format) for c in outer.copies] == [
            ("Steam", CopyFormat.DIGITAL)
        ]
        assert outer.sessions[0].progress == 30.5  # 1830 minutes
        assert len(hollow.copies) == 1
        assert hollow.sessions[0].progress == 40.0  # 45 minutes on Steam never lowers it
    report = result.report
    assert (report.read, report.created, report.updated) == (4, 2, 2)
    assert report.counts["platform Steam added"] == 1


def test_playtime_goes_to_the_latest_session(
    sessions: sessionmaker[Session], library: dict[str, uuid.UUID]
) -> None:
    with sessions.begin() as db:
        entry = entry_of(db, library["outer"])
        entry.sessions[0].status = Status.FINISHED
        service.add_session(db, entry, {})

    run_import(sessions, owned_games())

    with sessions() as db:
        first, replay = entry_of(db, library["outer"]).sessions
        assert (first.progress, replay.progress) == (5.0, 30.5)


def test_unknown_games_become_backlog_entries_flagged_for_review(
    sessions: sessionmaker[Session], library: dict[str, uuid.UUID]
) -> None:
    result = run_import(sessions, owned_games())

    with sessions() as db:
        hades_id = work_by_steam(db, "1145360")
        assert hades_id is not None and hades_id != library["hades"]
        hades = entry_of(db, hades_id)
        assert hades.work.original_title == "Hades"
        assert [s.status for s in hades.sessions] == [Status.BACKLOG]
        assert hades.sessions[0].progress == 52.0  # 3121 minutes, rounded to 0.1 h
        assert [c.platform.name for c in hades.copies] == ["Steam"]

        portal_id = work_by_steam(db, "620")
        assert portal_id is not None
        assert entry_of(db, portal_id).sessions[0].progress is None  # never played

        item = review_item(db, "1145360")
        assert item.payload["entry_id"] == str(hades.id)
        proposal, similar = item.candidates
        assert (proposal["kind"], proposal["work_id"]) == ("new entry", str(hades_id))
        assert proposal["cover_url"].endswith("/1145360/capsule_616x353.jpg")  # not the hero
        assert (similar["source"], similar["work_id"], similar["year"]) == (
            "library",
            str(library["hades"]),
            2020,
        )
        assert len(review_item(db, "620").candidates) == 1
    assert {new.title for new in result.new_entries} == {"Hades", "Portal 2"}
    assert result.report.counts["new entries with a similar library game"] == 1


def test_a_rerun_changes_nothing(
    sessions: sessionmaker[Session], library: dict[str, uuid.UUID]
) -> None:
    run_import(sessions, owned_games())
    with sessions() as db:
        before = [count(db, model) for model in (Work, Entry, Copy, ImportReviewItem)]

    again = run_import(sessions, owned_games())

    with sessions() as db:
        assert [count(db, model) for model in (Work, Entry, Copy, ImportReviewItem)] == before
    report = again.report
    assert (report.read, report.created, report.updated, report.skipped) == (4, 0, 0, 4)
    # The first run's new entries were never completed (no metadata, no cover; K.8).
    assert {new.title for new in again.new_entries} == {"Hades", "Portal 2"}


def test_completed_new_entries_are_left_alone_on_a_rerun(
    sessions: sessionmaker[Session], library: dict[str, uuid.UUID]
) -> None:
    """K.8: only entries an interrupted run left without metadata or a COVER come back."""
    first = run_import(sessions, owned_games())
    hades, portal = sorted(first.new_entries, key=lambda new: new.title)
    with sessions.begin() as db:
        work = db.get_one(Work, hades.work_id)
        work.details = {"developers": ["Supergiant Games"]}
        db.add(
            Cover(
                entry_id=hades.entry_id,
                source="steam",
                original_hash="h",
                original_file="h.jpg",
                width=460,
                height=215,
                method=CropMethod.MANUAL,
                current=True,
            )
        )
        db.get_one(Work, portal.work_id).details = {"developers": ["Valve"]}  # cover missing

    again = run_import(sessions, owned_games())

    assert [new.title for new in again.new_entries] == ["Portal 2"]
    assert again.report.counts["unfinished entries to complete"] == 1
    # Library games matched by their Steam ID are never "unfinished".
    assert library["outer"] not in {new.work_id for new in again.new_entries}


def test_more_playtime_on_a_rerun_raises_progress(
    sessions: sessionmaker[Session], library: dict[str, uuid.UUID]
) -> None:
    run_import(sessions, owned_games())

    later = OwnedGame(app_id="753640", name="Outer Wilds", playtime_minutes=2400)
    report = run_import(sessions, [later]).report

    with sessions() as db:
        outer = entry_of(db, library["outer"])
        assert outer.sessions[0].progress == 40.0
        assert len(outer.copies) == 1
    assert (report.updated, report.counts) == (1, {"playtime updated": 1})


def test_picking_the_library_game_merges_on_the_next_run(
    sessions: sessionmaker[Session], library: dict[str, uuid.UUID]
) -> None:
    run_import(sessions, owned_games())
    with sessions.begin() as db:
        resolve(review_item(db, "1145360"), ReviewAction.PICK, 1)

    report = run_import(sessions, owned_games()).report

    with sessions() as db:
        assert work_by_steam(db, "1145360") == library["hades"]
        hades = entry_of(db, library["hades"])
        assert {e.source: e.value for e in hades.work.external_ids} == {
            "rawg": "hades",
            "steam": "1145360",
        }
        assert [c.platform.name for c in hades.copies] == ["Steam"]
        assert hades.sessions[0].progress == 52.0
        titles = db.scalars(select(Work.original_title).where(Work.original_title == "Hades"))
        assert list(titles) == []  # the imported duplicate is gone
    assert report.counts["merged into a library game"] == 1

    third = run_import(sessions, owned_games()).report
    assert (third.created, third.updated, third.warnings) == (0, 0, [])


def test_confirming_the_new_entry_keeps_it(
    sessions: sessionmaker[Session], library: dict[str, uuid.UUID]
) -> None:
    run_import(sessions, owned_games())
    with sessions.begin() as db:
        resolve(review_item(db, "1145360"), ReviewAction.CONFIRM)

    report = run_import(sessions, owned_games()).report

    with sessions() as db:
        assert work_by_steam(db, "1145360") not in (None, library["hades"])
    assert "merged into a library game" not in report.counts


def test_an_edited_new_entry_is_not_merged(
    sessions: sessionmaker[Session], library: dict[str, uuid.UUID]
) -> None:
    run_import(sessions, owned_games())
    with sessions.begin() as db:
        imported = work_by_steam(db, "1145360")
        assert imported is not None
        entry_of(db, imported).sessions[0].note = "great"
        resolve(review_item(db, "1145360"), ReviewAction.PICK, 1)

    report = run_import(sessions, owned_games()).report

    with sessions() as db:
        assert work_by_steam(db, "1145360") == imported
    assert any("merge it into the picked game by hand" in w for w in report.warnings)


def test_a_new_entry_deleted_in_the_app_is_not_recreated(
    sessions: sessionmaker[Session], library: dict[str, uuid.UUID]
) -> None:
    run_import(sessions, owned_games())
    with sessions.begin() as db:
        portal = work_by_steam(db, "620")
        assert portal is not None
        service.delete_entry(db, entry_of(db, portal))

    report = run_import(sessions, owned_games()).report

    with sessions() as db:
        assert work_by_steam(db, "620") is None
    assert (report.created, report.counts["deleted in the app, not re-created"]) == (0, 1)


def test_a_dry_run_changes_nothing(
    sessions: sessionmaker[Session], library: dict[str, uuid.UUID]
) -> None:
    result = run_import(sessions, owned_games(), dry_run=True)

    with sessions() as db:
        assert [count(db, model) for model in (Work, Copy, ImportReviewItem)] == [3, 0, 0]
        assert entry_of(db, library["outer"]).sessions[0].progress == 5.0
    assert (result.report.dry_run, result.report.created, result.new_entries) == (True, 2, [])


def test_new_entries_are_completed_and_failures_are_warnings() -> None:
    report = ImportReport(importer=IMPORTER)
    new = [NewSteamEntry(uuid.uuid4(), uuid.uuid4(), title) for title in ("A", "B", "C")]
    seen: list[str] = []

    def complete(entry: NewSteamEntry) -> Mapping[str, Any]:
        seen.append(entry.title)
        if entry.title == "B":
            raise RuntimeError("boom")
        return {"cover": {"status": "fetched" if entry.title == "A" else "exhausted"}}

    complete_new_entries(SteamImportResult(report, new), complete)

    assert seen == ["A", "B", "C"]
    assert report.counts == {"new entries completed": 2, "covers fetched": 1}
    assert report.warnings == ["'B': metadata / cover failed: boom"]


def test_similar_titles_use_the_matching_threshold(
    sessions: sessionmaker[Session], library: dict[str, uuid.UUID]
) -> None:
    add_game(sessions, "Portal", {"rawg": "portal"})
    add_game(sessions, "Celeste", {"rawg": "celeste"})

    run_import(sessions, [OwnedGame("620", "Portal 2", 0)])

    with sessions() as db:
        titles = [c["title"] for c in review_item(db, "620").candidates]
    assert titles == ["Portal 2", "Portal"]
    assert load_match_settings().min_similarity > 0


# --- entry points ------------------------------------------------------------------------


def test_cli_without_a_key_says_what_to_set(
    settings: Settings, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MEDIARY_DATA_DIR", str(settings.data_dir))

    with pytest.raises(SystemExit, match=r"\[keys\] steam"):
        main(["import", "steam", "--dry-run"])


def test_api_job_fails_with_the_reason_without_a_key(app_client: TestClient) -> None:
    response = app_client.post("/api/imports/steam", json={})
    assert response.status_code == 202
    app_client.app.state.jobs.wait_idle()

    job = app_client.get(f"/api/jobs/{response.json()['job_id']}").json()
    assert (job["kind"], job["status"]) == ("import:steam", "failed")
    assert "[keys] steam" in job["message"]


# --- stage 46: same-title join ----------------------------------------------------------


def test_an_unknown_game_joins_the_one_library_game_with_the_same_title(
    sessions: sessionmaker[Session],
) -> None:
    sheet = add_game(sessions, "HADES", {"rawg": "hades"}, year=2020)

    result = run_import(sessions, owned_games())

    with sessions() as db:
        assert work_by_steam(db, "1145360") == sheet
        entry = entry_of(db, sheet)
        assert [c.platform.name for c in entry.copies] == ["Steam"]
        assert entry.sessions[0].progress == 52.0
        assert (
            db.scalar(select(ImportReviewItem).where(ImportReviewItem.source_key == "1145360"))
            is None
        )
    assert result.report.counts["matched to a library game by title"] == 1
    assert "Hades" not in {new.title for new in result.new_entries}


def test_two_library_games_with_the_same_title_still_go_to_review(
    sessions: sessionmaker[Session],
) -> None:
    first = add_game(sessions, "Hades", {"rawg": "hades"}, year=2020)
    second = add_game(sessions, "Hades", {"rawg": "hades-2018"}, year=2018)

    run_import(sessions, owned_games())

    with sessions() as db:
        assert work_by_steam(db, "1145360") not in (None, first, second)
        assert len(review_item(db, "1145360").candidates) == 3
