"""Locked WORK fields hold through a spreadsheet re-run (stage 29)."""

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mediary.imports.spreadsheet import run_import as run_spreadsheet
from mediary.library import locks
from mediary.library.models import Work
from tests.imports.test_enrichment import load
from tests.imports.test_locked_fields import edit, revert


def test_a_spreadsheet_rerun_keeps_the_edits(
    sessions: sessionmaker[Session], make_xlsx: Any, row: Any
) -> None:
    path = make_xlsx({"2026": [row("Super Mario Oddyssey", year=2017.0, hours="20")]})
    run_spreadsheet(sessions, path, dry_run=False)
    with sessions() as db:
        work_id = db.scalars(select(Work.id)).one()
    edit(
        sessions,
        work_id,
        original_title="Super Mario Odyssey",
        release_date=date(2017, 10, 27),
        length=12.5,
    )

    report = run_spreadsheet(sessions, path, dry_run=False)

    work, _ = load(sessions, work_id)
    assert (work.original_title, work.release_date, work.length) == (
        "Super Mario Odyssey",
        date(2017, 10, 27),
        12.5,
    )
    # The sheet's year holds the edited day, so only the title and LENGTH differ.
    assert report.counts[locks.KEPT] == 2
    # The sheet's own value is what Revert brings back.
    revert(sessions, work_id, "original_title")
    assert load(sessions, work_id)[0].original_title == "Super Mario Oddyssey"
