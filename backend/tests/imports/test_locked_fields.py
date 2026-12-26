"""Locked WORK fields hold through every writer; the manual Enrich / refresh (stage 29)."""

import uuid
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mediary.imports import refresh
from mediary.imports.enrichment import enrich_work, run_enrichment
from mediary.imports.letterboxd import read_export
from mediary.imports.letterboxd import run_import as run_letterboxd
from mediary.imports.review import ImportReviewItem, ReviewAction, ReviewState, resolve
from mediary.library import locks, work_edit
from mediary.library.enums import DatePrecision, Medium
from mediary.library.models import Entry, Work
from mediary.library.quick_add import complete_entry
from mediary.metadata.types import fetched_on_key
from tests.imports.test_enrichment import FakeSource, add_work, candidate, load
from tests.imports.test_film_enrichment import FakeTmdb, arrival
from tests.imports.test_letterboxd import export_zip

ODYSSEY = candidate(
    "steam",
    "494420",
    "Super Mario Odyssey",
    date(2017, 10, 27),
    ids={"wikidata": "Q27863114"},
    polish="Super Mario Odyssey (pl)",
    details={"developers": ["Nintendo EPD"]},
)
ODYSSEY_HLTB = candidate("hltb", "50000", "Super Mario Odyssey", date(2017, 1, 1), hours=12.5)


def edit(sessions: sessionmaker[Session], work_id: uuid.UUID, **changes: Any) -> None:
    with sessions.begin() as db:
        work_edit.update_work(db, db.get_one(Work, work_id), changes)


def revert(sessions: sessionmaker[Session], work_id: uuid.UUID, field: str) -> None:
    with sessions.begin() as db:
        work_edit.revert_field(db, db.get_one(Work, work_id), field)


def sources() -> tuple[FakeSource, FakeSource]:
    steam = FakeSource("steam", {"Super Mario Odyssey": [ODYSSEY]})
    hltb = FakeSource("hltb", {"Super Mario Odyssey": [ODYSSEY_HLTB]})
    return steam, hltb


def test_a_renamed_typo_is_found_by_enrich_and_the_title_stays_as_edited(
    sessions: sessionmaker[Session],
) -> None:
    """AC1: "Super Mario Oddyssey" → "Super Mario Odyssey", then Enrich finds the game."""
    work_id = add_work(sessions, "Super Mario Oddyssey", 2017)
    steam, hltb = sources()
    run_enrichment(sessions, [steam], hltb)  # the typo: nothing found → review
    with sessions.begin() as db:
        [item] = db.scalars(select(ImportReviewItem))
        resolve(item, ReviewAction.KEEP_UNMATCHED)

    edit(sessions, work_id, original_title="Super Mario Odyssey")
    report = enrich_work(sessions, [steam], hltb, work_id, manual=True)

    work, ids = load(sessions, work_id)
    assert work.original_title == "Super Mario Odyssey"
    assert ids["steam"] == "494420"
    assert (work.release_date, work.polish_title) == (
        date(2017, 10, 27),
        "Super Mario Odyssey (pl)",
    )
    assert work.length == 12.5
    assert report.counts["refreshed from sources"] == 1
    with sessions() as db:  # the "keep unmatched" decision is answered by the match
        assert list(db.scalars(select(ImportReviewItem))) == []


def test_a_manual_enrich_with_nothing_found_reopens_the_review_item(
    sessions: sessionmaker[Session],
) -> None:
    work_id = add_work(sessions, "Nothing Like It", 2017)
    steam, hltb = sources()
    run_enrichment(sessions, [steam], hltb)
    with sessions.begin() as db:
        [item] = db.scalars(select(ImportReviewItem))
        resolve(item, ReviewAction.KEEP_UNMATCHED)

    enrich_work(sessions, [steam], hltb, work_id, manual=True)

    with sessions() as db:
        [item] = db.scalars(select(ImportReviewItem))
        assert item.state is ReviewState.OPEN


def test_a_typed_length_survives_enrichment_runs(sessions: sessionmaker[Session]) -> None:
    """AC2 (the score side is in tests/api/test_works.py)."""
    work_id = add_work(sessions, "Super Mario Odyssey", 2017)
    edit(sessions, work_id, length=40.0)
    steam, hltb = sources()

    run_enrichment(sessions, [steam], hltb)  # `mediary enrich game`
    enrich_work(sessions, [steam], hltb, work_id, manual=True)

    work, ids = load(sessions, work_id)
    assert work.length == 40.0
    assert ids["steam"] == "494420"  # the rest was still filled
    assert locks.locks(work) == {"length": None}  # the value before the edit, for Revert


def test_revert_then_enrich_restores_the_fetched_length(sessions: sessionmaker[Session]) -> None:
    """AC5."""
    work_id = add_work(sessions, "Super Mario Odyssey", 2017, length=12.5)
    edit(sessions, work_id, length=40.0)

    revert(sessions, work_id, "length")
    work, _ = load(sessions, work_id)
    assert (work.length, locks.locks(work)) == (12.5, {})

    steam, hltb = sources()
    enrich_work(sessions, [steam], hltb, work_id, manual=True)
    work, _ = load(sessions, work_id)
    assert (work.length, locks.locks(work)) == (12.5, {})


def test_a_manual_enrich_replaces_details_and_only_fills_the_rest(
    sessions: sessionmaker[Session],
) -> None:
    work_id = add_work(sessions, "Super Mario Odyssey", 2017, ids={"steam": "494420"}, length=3.0)
    with sessions.begin() as db:
        db.get_one(Work, work_id).details = {"developers": ["Old"]}
    edit(sessions, work_id, polish_title=None)
    steam, hltb = sources()

    report = enrich_work(sessions, [steam], hltb, work_id, manual=True)

    work, _ = load(sessions, work_id)
    assert work.details["developers"] == ["Nintendo EPD"]  # SOURCE-owned: replaced
    assert work.polish_title is None  # locked
    assert report.counts[locks.KEPT] == 1
    # A year is refined; a known LENGTH (e.g. the sheet's hours) is kept.
    assert (work.release_date, work.release_precision) == (date(2017, 10, 27), DatePrecision.DAY)
    assert work.length == 3.0


def test_edited_creators_survive_enrich_and_revert_brings_the_fetched_ones(
    sessions: sessionmaker[Session],
) -> None:
    # Beta round, global observation 5: the creator (an album's artist) is editable + locked.
    work_id = add_work(sessions, "Super Mario Odyssey", 2017, ids={"steam": "494420"})
    edit(sessions, work_id, creators=[" Nintendo ", "", "Nintendo"])
    steam, hltb = sources()

    report = enrich_work(sessions, [steam], hltb, work_id, manual=True)

    work, _ = load(sessions, work_id)
    assert work.details["developers"] == ["Nintendo"]  # trimmed, blank and repeat dropped
    assert report.counts[locks.KEPT] == 1
    assert locks.locks(work) == {"creators": ["Nintendo EPD"]}  # the latest fetched value

    revert(sessions, work_id, "creators")
    work, _ = load(sessions, work_id)
    assert (work.details["developers"], locks.locks(work)) == (["Nintendo EPD"], {})


def test_cleared_creators_stay_cleared(sessions: sessionmaker[Session]) -> None:
    work_id = add_work(sessions, "Super Mario Odyssey", 2017, ids={"steam": "494420"})
    edit(sessions, work_id, creators=[])
    steam, hltb = sources()

    run_enrichment(sessions, [steam], hltb)
    enrich_work(sessions, [steam], hltb, work_id, manual=True)

    work, _ = load(sessions, work_id)
    assert "developers" not in work.details


def test_a_removed_id_is_not_added_back(sessions: sessionmaker[Session]) -> None:
    wrong = candidate("steam", "1", "Super Mario Odyssey", date(2017, 1, 1))
    work_id = add_work(sessions, "Super Mario Odyssey", 2017, ids={"steam": "1"})
    with sessions.begin() as db:
        work_edit.set_external_ids(db, db.get_one(Work, work_id), {})
    steam = FakeSource("steam", {"Super Mario Odyssey": [wrong]})

    enrich_work(sessions, [steam], None, work_id, manual=True)

    assert "steam" not in load(sessions, work_id)[1]


def test_a_films_edited_title_and_polish_title_survive_the_tmdb_refresh(
    sessions: sessionmaker[Session],
) -> None:
    """AC3: the refresh on entry open."""
    film = add_work(sessions, "Arival", 2016, ids={"tmdb_movie": "329865"})
    with sessions.begin() as db:
        work = db.get_one(Work, film)
        work.medium = Medium.FILM
        work.details = {fetched_on_key("tmdb_movie"): "2026-01-01"}
    edit(sessions, film, original_title="Arrival (director's cut)", polish_title=None)

    report = refresh.refresh_work(sessions, [FakeTmdb([arrival()])], film)

    work, _ = load(sessions, film)
    assert work.original_title == "Arrival (director's cut)"
    assert work.polish_title is None  # cleared by hand: not filled
    assert work.details["directors"] == ["Denis Villeneuve"]
    assert report.counts[locks.KEPT] == 1


def test_a_letterboxd_rerun_keeps_the_edits(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    films = read_export(export_zip(tmp_path))
    run_letterboxd(sessions, films)
    with sessions() as db:
        work_id = db.scalars(select(Work.id).where(Work.original_title == "Arrival")).one()
    edit(sessions, work_id, polish_title="Nowy początek", length=118.0)

    run_letterboxd(sessions, films)

    work, _ = load(sessions, work_id)
    assert (work.original_title, work.polish_title, work.length) == (
        "Arrival",
        "Nowy początek",
        118.0,
    )


class FakePipeline:
    def __init__(self) -> None:
        self.fetched: list[uuid.UUID] = []

    def fetch(self, entry_id: uuid.UUID, *, new: bool = False) -> Any:
        self.fetched.append(entry_id)

        class Result:
            def as_dict(self) -> dict[str, str]:
                return {"status": "fetched"}

        return Result()


def test_quick_add_completion_keeps_locks_and_enrich_fetches_a_missing_cover(
    sessions: sessionmaker[Session],
) -> None:
    work_id = add_work(sessions, "Super Mario Odyssey", 2017, ids={"steam": "494420"})
    edit(sessions, work_id, release_date=date(2017, 1, 1), release_precision=DatePrecision.YEAR)
    with sessions() as db:
        entry_id = db.scalars(select(Entry.id)).one()
    steam, hltb = sources()
    pipeline = FakePipeline()
    seen: list[str] = []

    result = complete_entry(
        sessions,
        [steam],
        hltb,
        pipeline,  # type: ignore[arg-type]
        work_id,
        entry_id,
        lambda _, label: seen.append(label),
        manual=True,
    )

    work, _ = load(sessions, work_id)
    assert (work.release_date, work.release_precision) == (date(2017, 1, 1), DatePrecision.YEAR)
    assert result["enrichment"]["counts"]["kept your edit"] == 1
    assert result["cover"] == {"status": "fetched"}
    assert (pipeline.fetched, seen) == ([entry_id], ["metadata", "cover"])
    # A QUICK-ADD completion (not manual) also keeps the lock.
    complete_entry(sessions, [steam], hltb, pipeline, work_id, entry_id)  # type: ignore[arg-type]
    assert load(sessions, work_id)[0].release_precision is DatePrecision.YEAR
