"""The spreadsheet importer, its covers and its shopping sheet with PROTECTED entries and
DELETED ENTRIES (stage 48, ADR-0023; audit rows 5, 6, 10)."""

from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, sessionmaker

from mediary.covers.models import Cover
from mediary.covers.storage import CoverStore
from mediary.imports.spreadsheet import run_import
from mediary.imports.spreadsheet.shopping import run_shopping_import
from mediary.library import protection
from mediary.library.deletions import BLOCKED
from mediary.library.models import EntrySession, Platform, WantLine
from mediary.library.seed import seed_platforms
from tests.imports.spreadsheet.test_covers import GREEN, RED
from tests.imports.spreadsheet.test_shopping import _seed as seed_shopping
from tests.imports.spreadsheet.test_shopping import book as shopping_book
from tests.protection_helpers import entry_data, owner_delete, restore_all, set_protected, titles


def seed(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as db:
        seed_platforms(db)


def test_a_protected_game_keeps_every_value_the_sheet_would_change(
    sessions: sessionmaker[Session], make_xlsx: Any, row: Any
) -> None:
    seed(sessions)
    run_import(
        sessions, make_xlsx({"2026": [row("Celeste", 2018.0, "PC", "8", 3.0)]}), dry_run=False
    )
    set_protected(sessions, True)
    before = entry_data(sessions)
    changed = make_xlsx(
        {"2026": [row("Celeste", 2019.0, "Wii", "9", 1.0, finished=True, rating=4.0)]}
    )

    report = run_import(sessions, changed, dry_run=False)

    assert entry_data(sessions) == before
    assert report.counts[protection.SKIPPED] == 1
    set_protected(sessions, None)  # control: the MEDIUM default is off, so the sheet applies
    run_import(sessions, changed, dry_run=False)
    with sessions() as db:
        session = db.scalars(select(EntrySession)).one()
        assert session.quality == 8


def test_a_deleted_game_is_not_recreated_until_restored(
    sessions: sessionmaker[Session], make_xlsx: Any, row: Any
) -> None:
    seed(sessions)
    book = make_xlsx({"2026": [row("Celeste"), row("Tunic")]})
    run_import(sessions, book, dry_run=False)
    owner_delete(sessions, "Tunic")

    report = run_import(sessions, book, dry_run=False)

    assert titles(sessions) == {"Celeste"}
    assert report.counts[BLOCKED] == 1
    restore_all(sessions)
    run_import(sessions, book, dry_run=False)
    assert titles(sessions) == {"Celeste", "Tunic"}


def test_a_blank_platform_cell_keeps_the_sessions_platform(
    sessions: sessionmaker[Session], make_xlsx: Any, row: Any
) -> None:
    """Feature A: what the owner set (here: Steam) is never cleared by an empty cell."""
    seed(sessions)
    book = make_xlsx({"2026": [row("Celeste", 2018.0, None, "8", 3.0)]})
    run_import(sessions, book, dry_run=False)
    with sessions.begin() as db:
        steam = db.scalars(select(Platform).where(Platform.name == "Steam")).one()
        db.scalars(select(EntrySession)).one().platform = steam

    run_import(sessions, book, dry_run=False)

    with sessions() as db:
        platform = db.scalars(select(EntrySession)).one().platform
        assert platform is not None and platform.name == "Steam"


def test_sheet_pictures_never_reach_a_protected_entry(
    sessions: sessionmaker[Session], make_xlsx: Any, row: Any, tmp_path: Path
) -> None:
    seed(sessions)
    plain = make_xlsx({"2026": [row("Celeste"), row("Tunic")]})
    run_import(sessions, plain, dry_run=False)
    set_protected(sessions, True)
    with_pictures = make_xlsx(
        {"2026": [row("Celeste"), row("Tunic")]}, images={"2026": [(2, GREEN), (3, RED)]}
    )
    store = CoverStore.for_data_dir(tmp_path / "data")

    report = run_import(sessions, with_pictures, dry_run=False, covers=store)

    assert report.counts[f"covers {protection.SKIPPED}"] == 2
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Cover)) == 0


def test_the_shopping_sheet_adds_no_want_line_to_a_protected_entry(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    seed_shopping(sessions)
    set_protected(sessions, True)
    before = entry_data(sessions)

    report = run_shopping_import(sessions, shopping_book(tmp_path), dry_run=False)

    assert entry_data(sessions) == before
    assert report.counts[f"want lines {protection.SKIPPED}"] == 1
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(WantLine)) == 0
        assert db.scalar(text("SELECT count(*) FROM shopping_items")) == 4
