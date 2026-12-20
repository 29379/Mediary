"""The saved-page import into the library: matching, scores, ratings, review, re-runs."""

import uuid
from collections.abc import Mapping
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from mediary.cli import main
from mediary.config import Settings
from mediary.imports.links import ImportLink
from mediary.imports.review import (
    ImportReviewItem,
    ReviewAction,
    ReviewKind,
    ReviewState,
    resolve,
)
from mediary.imports.saved_pages import SavedRating, run_import, run_saved_pages_import
from mediary.library.enums import DatePrecision, Medium, Status
from mediary.library.models import Entry, EntrySession, ImportedScore, Work, WorkExternalId
from mediary.library.rules import new_entry, queue_replay

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "saved_pages"


def add_game(
    sessions: sessionmaker[Session],
    title: str,
    *,
    ids: Mapping[str, str] | None = None,
    year: int | None = None,
    rating: int | None = None,
    unsplit: bool = True,
    imported_from: str | None = None,
) -> uuid.UUID:
    with sessions.begin() as db:
        work = Work(
            medium=Medium.GAME,
            original_title=title,
            release_date=date(year, 1, 1) if year else None,
            release_precision=DatePrecision.YEAR if year else DatePrecision.UNKNOWN,
            external_ids=[WorkExternalId(source=s, value=v) for s, v in (ids or {}).items()],
        )
        entry = new_entry(work)
        session = entry.sessions[0]
        if rating is not None:
            session.status = Status.FINISHED
            session.quality = session.enjoyment = rating
            session.unsplit = unsplit
        if imported_from and rating is not None:
            session.imported_scores.append(
                ImportedScore(source=imported_from, value=rating / 2, scale_min=0, scale_max=5)
            )
        db.add(entry)
        db.flush()
        return work.id


def sessions_of(db: Session, work_id: uuid.UUID) -> list[EntrySession]:
    entry = db.scalar(
        select(Entry)
        .where(Entry.work_id == work_id)
        .options(selectinload(Entry.sessions).selectinload(EntrySession.imported_scores))
    )
    assert entry is not None
    return list(entry.sessions)


def review(db: Session, site: str, key: str, kind: ReviewKind) -> ImportReviewItem:
    item = db.scalar(
        select(ImportReviewItem).where(
            ImportReviewItem.importer == site,
            ImportReviewItem.source_key == key,
            ImportReviewItem.kind == kind,
        )
    )
    assert item is not None
    return item


def saved(key: str, title: str, value: float | None, **more: object) -> SavedRating:
    fields: dict[str, object] = {"year": None, "rated_on": None, **more}
    return SavedRating(site="metacritic", key=key, title=title, value=value, **fields)  # type: ignore[arg-type]


def test_glitchwave_scores_fill_unrated_games(sessions: sessionmaker[Session]) -> None:
    outer = add_game(sessions, "Outer Wilds", year=2019)
    add_game(sessions, "Celeste", year=2018)

    report = run_saved_pages_import(sessions, "glitchwave", FIXTURES / "glitchwave.html")

    assert (report.read, report.created) == (5, 2)
    assert report.counts["no score on the page"] == 2
    assert report.counts["ratings set"] == 2
    assert [row.title for row in report.unmatched] == ["Hollow Knight"]
    with sessions() as db:
        (session,) = sessions_of(db, outer)
        assert (session.quality, session.enjoyment, session.unsplit) == (9, 9, True)
        (score,) = session.imported_scores
        assert (score.source, score.value, score.scale_min, score.scale_max) == (
            "glitchwave",
            4.5,
            0.5,
            5.0,
        )
        assert score.rated_on == date(2024, 1, 15)
        assert db.scalar(select(ImportLink.source_key).where(ImportLink.session == session)) == (
            "outer-wilds"
        )


def test_rerun_adds_nothing_and_updates_a_changed_score(sessions: sessionmaker[Session]) -> None:
    outer = add_game(sessions, "Outer Wilds")
    run_import(sessions, "metacritic", [saved("ow", "Outer Wilds", 8)])

    again = run_import(sessions, "metacritic", [saved("ow", "Outer Wilds", 8)])
    assert (again.created, again.updated, again.skipped) == (0, 0, 1)

    changed = run_import(sessions, "metacritic", [saved("ow", "Outer Wilds", 9)])
    assert changed.updated == 1
    with sessions() as db:
        (session,) = sessions_of(db, outer)
        assert [s.value for s in session.imported_scores] == [9.0]
        # The ratings were 8 from this same score: a different value is a conflict now.
        assert (session.quality, session.enjoyment) == (8, 8)
        assert review(db, "metacritic", "ow", ReviewKind.CONFLICT).candidates[1]["rating"] == 9


def test_hltb_matches_by_id_before_title(sessions: sessionmaker[Session]) -> None:
    by_id = add_game(sessions, "Outer Wilds (Archaeologist Edition)", ids={"hltb": "68151"})
    add_game(sessions, "Outer Wilds")  # same title, no HLTB id: not the one

    report = run_saved_pages_import(sessions, "hltb", FIXTURES / "hltb.html")

    assert report.counts["matched by hltb id"] == 1
    assert report.counts["not rated"] == 1  # Portal 2 at 0 %
    with sessions() as db:
        (session,) = sessions_of(db, by_id)
        assert session.quality == 9  # 90 %


def test_ratings_split_by_the_user_are_never_touched(sessions: sessionmaker[Session]) -> None:
    hades = add_game(sessions, "Hades", rating=10, unsplit=False)

    report = run_import(sessions, "metacritic", [saved("hades", "Hades", 6)])

    assert report.counts["your own ratings kept"] == 1
    with sessions() as db:
        (session,) = sessions_of(db, hades)
        assert (session.quality, session.enjoyment, session.unsplit) == (10, 10, False)
        assert [s.source for s in session.imported_scores] == ["metacritic"]
        assert db.scalars(select(ImportReviewItem)).first() is None


def test_a_rating_conflict_is_decided_in_review(sessions: sessionmaker[Session]) -> None:
    hades = add_game(sessions, "Hades", rating=8, imported_from="spreadsheet")
    rows = [saved("hades", "Hades", 6)]

    first = run_import(sessions, "metacritic", rows)
    assert first.counts["rating conflicts sent to review"] == 1
    with sessions.begin() as db:
        item = review(db, "metacritic", "hades", ReviewKind.CONFLICT)
        assert [(c["source"], c["value"]) for c in item.candidates] == [
            ("spreadsheet", "4 ★"),
            ("Metacritic", "3 ★ (6 of 10)"),
        ]
        resolve(item, ReviewAction.PICK, fields={"quality": 0, "enjoyment": 1})

    second = run_import(sessions, "metacritic", rows)
    assert second.counts["review decisions applied"] == 1
    with sessions() as db:
        (session,) = sessions_of(db, hades)
        assert (session.quality, session.enjoyment, session.unsplit) == (8, 6, False)

    third = run_import(sessions, "metacritic", rows)
    assert (third.updated, third.skipped) == (0, 1)


def test_keeping_the_current_rating_stops_the_conflict(sessions: sessionmaker[Session]) -> None:
    hades = add_game(sessions, "Hades", rating=8, imported_from="spreadsheet")
    rows = [saved("hades", "Hades", 6)]
    run_import(sessions, "metacritic", rows)
    with sessions.begin() as db:
        resolve(review(db, "metacritic", "hades", ReviewKind.CONFLICT), ReviewAction.CONFIRM)

    again = run_import(sessions, "metacritic", rows)
    assert "rating conflicts sent to review" not in again.counts
    with sessions() as db:
        (session,) = sessions_of(db, hades)
        assert (session.quality, session.enjoyment) == (8, 8)


def test_a_changed_site_score_reopens_a_decided_conflict(sessions: sessionmaker[Session]) -> None:
    """K.9: a decision holds for the score it was made on; a new score asks again."""
    add_game(sessions, "Hades", rating=8, imported_from="spreadsheet")
    run_import(sessions, "metacritic", [saved("hades", "Hades", 6)])
    with sessions.begin() as db:
        resolve(review(db, "metacritic", "hades", ReviewKind.CONFLICT), ReviewAction.CONFIRM)

    again = run_import(sessions, "metacritic", [saved("hades", "Hades", 4)])

    assert again.counts["changed site ratings reopened"] == 1
    with sessions() as db:
        item = review(db, "metacritic", "hades", ReviewKind.CONFLICT)
        assert (item.state, item.choice) == (ReviewState.OPEN, None)
        assert item.candidates[1]["value"] == "2 ★ (4 of 10)"


def test_unsure_matches_go_to_review_and_a_pick_links_them(
    sessions: sessionmaker[Session],
) -> None:
    witcher = add_game(sessions, "The Witcher 3: Wild Hunt - Complete Edition", year=2015)
    rows = [saved("w3", "The Witcher 3: Wild Hunt", 7)]

    first = run_import(sessions, "metacritic", rows)
    assert first.unmatched[0].reason == "no exact title match"
    with sessions.begin() as db:
        item = review(db, "metacritic", "w3", ReviewKind.MATCH)
        assert item.candidates[0]["work_id"] == str(witcher)
        assert item.payload["score"] == 7
        resolve(item, ReviewAction.CONFIRM)

    second = run_import(sessions, "metacritic", rows)
    assert second.created == 1
    with sessions() as db:
        (session,) = sessions_of(db, witcher)
        assert session.quality == 7


def test_kept_unmatched_rows_are_skipped(sessions: sessionmaker[Session]) -> None:
    add_game(sessions, "Tunic")
    rows = [saved("tunic-2", "Tunic 2", 9)]
    run_import(sessions, "metacritic", rows)
    with sessions.begin() as db:
        resolve(review(db, "metacritic", "tunic-2", ReviewKind.MATCH), ReviewAction.KEEP_UNMATCHED)

    again = run_import(sessions, "metacritic", rows)
    assert (again.skipped, again.counts["kept unmatched in review"]) == (1, 1)


def test_titles_shared_by_two_games_or_off_by_years_need_review(
    sessions: sessionmaker[Session],
) -> None:
    add_game(sessions, "Prey", year=2006)
    add_game(sessions, "Prey", year=2017)
    add_game(sessions, "Doom", year=1993)

    report = run_import(
        sessions,
        "metacritic",
        [saved("prey", "Prey", 8), saved("doom", "Doom", 9, year=2016)],
    )

    assert [row.reason for row in report.unmatched] == [
        "several library games share the title",
        "no exact title match",
    ]
    with sessions() as db:
        assert len(review(db, "metacritic", "prey", ReviewKind.MATCH).candidates) == 2


def test_the_latest_rated_session_gets_the_score(sessions: sessionmaker[Session]) -> None:
    celeste = add_game(sessions, "Celeste", rating=8, imported_from="spreadsheet")
    with sessions.begin() as db:
        entry = db.scalar(select(Entry).where(Entry.work_id == celeste))
        assert entry is not None
        queue_replay(entry)  # an unrated Backlog replay

    run_import(sessions, "metacritic", [saved("celeste", "Celeste", 8)])

    with sessions() as db:
        first, replay = sessions_of(db, celeste)
        assert {s.source for s in first.imported_scores} == {"spreadsheet", "metacritic"}
        assert (replay.quality, replay.imported_scores) == (None, [])


def test_dry_run_changes_nothing(sessions: sessionmaker[Session]) -> None:
    outer = add_game(sessions, "Outer Wilds")

    report = run_import(sessions, "metacritic", [saved("ow", "Outer Wilds", 8)], dry_run=True)

    assert (report.dry_run, report.created) == (True, 1)
    with sessions() as db:
        (session,) = sessions_of(db, outer)
        assert (session.quality, session.imported_scores) == (None, [])
        assert db.scalars(select(ImportLink)).first() is None


# --- entry points ----------------------------------------------------------------------


def test_cli(
    settings: Settings,
    sessions: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("MEDIARY_DATA_DIR", str(settings.data_dir))
    add_game(sessions, "Hades")

    main(["import", "saved-pages", "metacritic", str(FIXTURES / "metacritic.html"), "--dry-run"])

    out = capsys.readouterr().out
    assert "dry run: metacritic: read 3, created 1" in out
    assert "to review: The Witcher 3: Wild Hunt" in out
    with pytest.raises(SystemExit, match="no file or folder"):
        main(["import", "saved-pages", "hltb", str(settings.data_dir / "nope.html")])


def test_api_job(app_client: TestClient, sessions: sessionmaker[Session]) -> None:
    hades = add_game(sessions, "Hades")
    body = {"site": "metacritic", "path": str(FIXTURES / "metacritic.html")}

    response = app_client.post("/api/imports/saved-pages", json=body)
    assert response.status_code == 202
    app_client.app.state.jobs.wait_idle()
    job = app_client.get(f"/api/jobs/{response.json()['job_id']}").json()
    assert (job["kind"], job["status"]) == ("import:metacritic", "succeeded")
    assert job["result"]["created"] == 1
    with sessions() as db:
        (session,) = sessions_of(db, hades)
        assert session.quality == 9

    missing = app_client.post("/api/imports/saved-pages", json={**body, "path": "C:/nope"})
    assert missing.status_code == 422
    unknown = app_client.post("/api/imports/saved-pages", json={**body, "site": "imdb"})
    assert unknown.status_code == 422
