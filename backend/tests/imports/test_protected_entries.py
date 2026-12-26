"""PROTECTED entries and DELETED ENTRIES on every write path (stage 48, ADR-0023).

Protection: each path runs once, the owner then removes what a re-run would write again (the
IMPORTED SCORES, a COPY, playtime), every ENTRY is protected, and the path runs again: every
row of every ENTRY table is unchanged and the report counts the skip. With the ENTRIES
unprotected (the control) the same run writes again, so the test proves the guard held.

Deletion: each importer runs, the owner deletes one ENTRY (recorded as the API does), the
importer runs again without re-creating it, and after Restore the next run brings it back.
"""

import uuid
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from mediary.imports import refresh
from mediary.imports.enrichment import enrich_work, run_enrichment
from mediary.imports.filmweb import read_csv as read_filmweb
from mediary.imports.filmweb import run_import as run_filmweb
from mediary.imports.generic_csv import parse_csv as parse_generic
from mediary.imports.generic_csv import run_import as run_generic
from mediary.imports.letterboxd import read_export
from mediary.imports.letterboxd import run_import as run_letterboxd
from mediary.imports.review import ImportReviewItem
from mediary.imports.rym import read_csv as read_rym
from mediary.imports.rym import run_import as run_rym
from mediary.imports.saved_pages import run_import as run_saved
from mediary.imports.steam_owned import run_import as run_steam
from mediary.library import protection
from mediary.library.deletions import BLOCKED
from mediary.library.enums import Medium
from mediary.library.models import Copy, ImportedScore, Work
from mediary.library.quick_add import complete_entry
from mediary.library.seed import seed_periods, seed_platforms
from mediary.metadata.types import fetched_on_key
from mediary.preferences.service import Preferences, load_preferences, save_preferences
from tests.imports.saved_pages.test_importer import add_game as add_saved_game
from tests.imports.saved_pages.test_importer import saved
from tests.imports.test_enrichment import add_work
from tests.imports.test_film_enrichment import FakeTmdb, arrival
from tests.imports.test_filmweb import CSV as FILMWEB_CSV
from tests.imports.test_generic_csv import EXAMPLE, STARS
from tests.imports.test_letterboxd import export_zip
from tests.imports.test_locked_fields import FakePipeline, sources
from tests.imports.test_rym import CSV as RYM_CSV
from tests.imports.test_steam_owned import add_game as add_steam_game
from tests.imports.test_steam_owned import owned_games
from tests.protection_helpers import (
    entry_data,
    owner_delete,
    restore_all,
    set_protected,
    titles,
)

SKIPPED = protection.SKIPPED


def drop_scores(sessions: sessionmaker[Session]) -> None:
    """The owner's edit a re-run would undo: every IMPORTED SCORE removed."""
    with sessions.begin() as db:
        db.execute(delete(ImportedScore))


def score_count(sessions: sessionmaker[Session]) -> int:
    with sessions() as db:
        return db.scalar(select(func.count()).select_from(ImportedScore)) or 0


@pytest.fixture
def seeded(sessions: sessionmaker[Session]) -> sessionmaker[Session]:
    with sessions.begin() as db:
        seed_periods(db)
        seed_platforms(db)
    return sessions


# --- the rated-row importers (audit row 9) -------------------------------------------------------

type Runner = Any


def letterboxd_runner(tmp_path: Path) -> Runner:
    films = read_export(export_zip(tmp_path))
    return lambda sessions: run_letterboxd(sessions, films)[0]


def filmweb_runner(_: Path) -> Runner:
    rows = read_filmweb(FILMWEB_CSV)
    return lambda sessions: run_filmweb(sessions, rows)[0]


def rym_runner(_: Path) -> Runner:
    rows = read_rym(RYM_CSV)
    return lambda sessions: run_rym(sessions, rows)[0]


def generic_runner(_: Path) -> Runner:
    rows = parse_generic(EXAMPLE.read_text("utf-8"), STARS)
    return lambda sessions: run_generic(sessions, rows, file_id="example", scale=STARS)[0]


RATED = {
    "letterboxd": letterboxd_runner,
    "filmweb": filmweb_runner,
    "rym": rym_runner,
    "generic_csv": generic_runner,
}


@pytest.mark.parametrize("name", RATED)
def test_a_rated_row_import_leaves_protected_entries_alone(
    name: str, seeded: sessionmaker[Session], tmp_path: Path
) -> None:
    run = RATED[name](tmp_path)
    run(seeded)
    drop_scores(seeded)
    set_protected(seeded, True)
    before = entry_data(seeded)

    report = run(seeded)

    assert entry_data(seeded) == before
    assert report.counts[SKIPPED] > 0
    set_protected(seeded, False)  # control: the same run writes the scores again
    run(seeded)
    assert score_count(seeded) > 0


@pytest.mark.parametrize("name", RATED)
def test_a_rated_row_import_never_recreates_a_deleted_entry(
    name: str, seeded: sessionmaker[Session], tmp_path: Path
) -> None:
    run = RATED[name](tmp_path)
    run(seeded)
    gone = sorted(titles(seeded))[0]
    owner_delete(seeded, gone)

    report = run(seeded)

    assert gone not in titles(seeded)
    assert report.counts[BLOCKED] >= 1
    restore_all(seeded)
    run(seeded)
    assert gone in titles(seeded)


def test_new_entries_start_unprotected_and_the_medium_default_applies(
    seeded: sessionmaker[Session], tmp_path: Path
) -> None:
    run = letterboxd_runner(tmp_path)
    run(seeded)
    with seeded() as db:
        assert set(db.scalars(text("SELECT protected FROM entries"))) == {None}
        assert protection.protected_entry_ids(db) == set()
    with seeded.begin() as db:
        defaults = {Medium.FILM: True}
        save_preferences(db, Preferences(protected_by_default=defaults))
    drop_scores(seeded)
    before = entry_data(seeded)

    report = run(seeded)  # the MEDIUM's default now protects every film without a switch

    assert entry_data(seeded) == before
    assert report.counts[SKIPPED] > 0
    with seeded.begin() as db:
        assert load_preferences(db).protected_by_default == {Medium.FILM: True}
    set_protected(seeded, False)  # an ENTRY's own switch beats its MEDIUM's default
    run(seeded)
    assert score_count(seeded) > 0


@pytest.mark.parametrize("name", RATED)
def test_a_rated_row_import_writes_the_entries_it_creates_under_the_medium_default(
    name: str, seeded: sessionmaker[Session], tmp_path: Path
) -> None:
    """Stage 51 (ADR-0027): with the MEDIUM's default on, the run that creates an ENTRY still
    writes its rows; the default holds from the next run on."""
    medium = {"letterboxd": Medium.FILM, "filmweb": Medium.FILM, "rym": Medium.ALBUM}
    with seeded.begin() as db:
        defaults = dict.fromkeys(Medium, True) if name == "generic_csv" else {medium[name]: True}
        save_preferences(db, Preferences(protected_by_default=defaults))
    run = RATED[name](tmp_path)

    first = run(seeded)

    assert score_count(seeded) > 0
    assert SKIPPED not in first.counts
    drop_scores(seeded)
    again = run(seeded)  # no longer new: the default protects them now
    assert again.counts[SKIPPED] > 0
    assert score_count(seeded) == 0


def test_completing_a_new_entry_ignores_the_medium_default(
    sessions: sessionmaker[Session],
) -> None:
    """Stage 51: QUICK-ADD's and an import's completion (`new=True`) fetch metadata and a cover
    under the MEDIUM's default; an ENTRY's own switch still stops it."""
    work_id = add_work(sessions, "Super Mario Odyssey", 2017, ids={"steam": "494420"})
    with sessions() as db:
        entry_id: uuid.UUID = db.scalars(text("SELECT id FROM entries")).one()
        entry_id = uuid.UUID(str(entry_id)) if not isinstance(entry_id, uuid.UUID) else entry_id
    with sessions.begin() as db:
        save_preferences(db, Preferences(protected_by_default={Medium.GAME: True}))
    steam, hltb = sources()
    pipeline = FakePipeline()

    held = complete_entry(sessions, [steam], hltb, pipeline, work_id, entry_id)  # type: ignore[arg-type]
    assert held["protected"] is True
    done = complete_entry(sessions, [steam], hltb, pipeline, work_id, entry_id, new=True)  # type: ignore[arg-type]
    assert "protected" not in done
    assert pipeline.fetched == [entry_id]
    assert done["enrichment"]["skipped"] == 0

    set_protected(sessions, True)  # the ENTRY's own switch wins even for a new ENTRY
    blocked = complete_entry(sessions, [steam], hltb, pipeline, work_id, entry_id, new=True)  # type: ignore[arg-type]
    assert blocked["protected"] is True


# --- Steam owned games (audit row 7) -----------------------------------------------------------


def test_steam_leaves_a_protected_game_without_copy_playtime_or_id(
    sessions: sessionmaker[Session],
) -> None:
    add_steam_game(sessions, "Outer Wilds", {"steam": "753640"}, progress=5.0)
    add_steam_game(sessions, "Hades", {"rawg": "hades"}, year=2020)  # joined by its title
    set_protected(sessions, True)
    before = entry_data(sessions)

    report = run_steam(sessions, owned_games()).report

    after = entry_data(sessions)
    old = dict(after)
    with sessions() as db:
        kept = set(db.scalars(select(Work.original_title)))
    assert {"Outer Wilds", "Hades"} <= kept
    assert len(kept) == 4  # Portal 2 and Hollow Knight are new; Hades was not duplicated
    for table in ("copies", "work_external_ids", "sessions"):
        mine = [row for row in old[table] if row in before[table]]
        assert mine == before[table]  # every row of the protected games is still there
    assert report.counts[SKIPPED] == 2
    with sessions() as db:
        copies = db.scalars(select(Copy)).all()
        assert len(copies) == 2  # only the two new games got a Steam COPY
    set_protected(sessions, False)  # control
    run_steam(sessions, owned_games())
    with sessions() as db:
        assert len(db.scalars(select(Copy)).all()) == 4


def test_steam_never_recreates_a_deleted_game_until_restored(
    sessions: sessionmaker[Session],
) -> None:
    run_steam(sessions, owned_games())
    owner_delete(sessions, "Portal 2")
    with sessions.begin() as db:  # without the old review rule, the record alone holds it
        db.execute(delete(ImportReviewItem).where(ImportReviewItem.source_key == "620"))

    report = run_steam(sessions, owned_games()).report

    assert "Portal 2" not in titles(sessions)
    assert report.counts[BLOCKED] == 1
    restore_all(sessions)
    run_steam(sessions, owned_games())
    assert "Portal 2" in titles(sessions)


def test_restore_also_frees_a_steam_game_its_review_item_held_back(
    sessions: sessionmaker[Session],
) -> None:
    run_steam(sessions, owned_games())
    owner_delete(sessions, "Portal 2")
    run_steam(sessions, owned_games())
    assert "Portal 2" not in titles(sessions)

    restore_all(sessions)
    run_steam(sessions, owned_games())

    assert "Portal 2" in titles(sessions)


# --- saved pages (audit row 8) -------------------------------------------------------------------


def test_saved_pages_leave_a_protected_game_alone(sessions: sessionmaker[Session]) -> None:
    add_saved_game(sessions, "Outer Wilds", year=2019)
    rows = [saved("1", "Outer Wilds", 90.0, year=2019)]
    run_saved(sessions, "metacritic", rows)
    drop_scores(sessions)
    set_protected(sessions, True)
    before = entry_data(sessions)

    report = run_saved(sessions, "metacritic", rows)

    assert entry_data(sessions) == before
    assert report.counts[SKIPPED] == 1
    set_protected(sessions, False)
    run_saved(sessions, "metacritic", rows)
    assert score_count(sessions) == 1


# --- enrichment, Enrich / refresh, QUICK-ADD completion, the TMDB refresh (rows 1-4) ----------


def test_an_enrichment_run_skips_a_protected_work(sessions: sessionmaker[Session]) -> None:
    add_work(sessions, "Super Mario Odyssey", 2017)
    set_protected(sessions, True)
    before = entry_data(sessions)
    steam, hltb = sources()

    report = run_enrichment(sessions, [steam], hltb)

    assert entry_data(sessions) == before
    assert report.counts[SKIPPED] == 1
    set_protected(sessions, False)
    assert run_enrichment(sessions, [steam], hltb).updated == 1


@pytest.mark.parametrize("manual", [True, False])
def test_enriching_one_protected_work_changes_nothing(
    sessions: sessionmaker[Session], manual: bool
) -> None:
    work_id = add_work(sessions, "Super Mario Odyssey", 2017, ids={"steam": "494420"})
    set_protected(sessions, True)
    before = entry_data(sessions)
    steam, hltb = sources()

    report = enrich_work(sessions, [steam], hltb, work_id, manual=manual)

    assert entry_data(sessions) == before
    assert report.counts[SKIPPED] == 1


def test_completing_a_protected_entry_changes_nothing(sessions: sessionmaker[Session]) -> None:
    work_id = add_work(sessions, "Super Mario Odyssey", 2017, ids={"steam": "494420"})
    with sessions() as db:
        entry_id: uuid.UUID = db.scalars(text("SELECT id FROM entries")).one()
        entry_id = uuid.UUID(str(entry_id)) if not isinstance(entry_id, uuid.UUID) else entry_id
    set_protected(sessions, True)
    before = entry_data(sessions)
    steam, hltb = sources()
    pipeline = FakePipeline()

    result = complete_entry(sessions, [steam], hltb, pipeline, work_id, entry_id)  # type: ignore[arg-type]

    assert result["protected"] is True
    assert pipeline.fetched == []
    assert entry_data(sessions) == before


def test_the_tmdb_refresh_skips_a_protected_film(sessions: sessionmaker[Session]) -> None:
    film = add_work(sessions, "Arrival", 2016, ids={"tmdb_movie": "329865"})
    with sessions.begin() as db:
        work = db.get_one(Work, film)
        work.medium = Medium.FILM
        work.details = {fetched_on_key("tmdb_movie"): "2026-01-01"}
    set_protected(sessions, True)
    before = entry_data(sessions)

    report = refresh.refresh_work(sessions, [FakeTmdb([arrival()])], film)

    assert entry_data(sessions) == before
    assert report.counts[SKIPPED] == 1
    set_protected(sessions, False)
    assert refresh.refresh_work(sessions, [FakeTmdb([arrival()])], film).updated == 1


def test_a_field_lock_still_holds_on_an_unprotected_entry(sessions: sessionmaker[Session]) -> None:
    """The lowest level (ADR-0009): an edited LENGTH survives with protection off."""
    from mediary.library import work_edit

    work_id = add_work(sessions, "Super Mario Odyssey", 2017)
    with sessions.begin() as db:
        work_edit.update_work(db, db.get_one(Work, work_id), {"length": 40.0})
    set_protected(sessions, False)
    steam, hltb = sources()

    run_enrichment(sessions, [steam], hltb)

    with sessions() as db:
        work = db.get_one(Work, work_id)
        assert work.length == 40.0
        assert work.release_date == date(2017, 10, 27)  # the rest was enriched
