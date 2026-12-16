"""The real games spreadsheet (skipped when local_files/Gaming backlog.xlsx is absent)."""

import pytest
from sqlalchemy.orm import Session, sessionmaker

from mediary.config.settings import REPO_ROOT
from mediary.imports.spreadsheet import run_import
from mediary.library.seed import seed_platforms

REAL_SPREADSHEET = REPO_ROOT / "local_files" / "Gaming backlog.xlsx"


@pytest.mark.realdata
def test_real_spreadsheet(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as db:
        seed_platforms(db)

    report = run_import(sessions, REAL_SPREADSHEET, dry_run=False)

    assert report.read == 253
    assert report.created == 253
    assert {
        sheet: report.counts[f"rows {sheet}"]
        for sheet in ("Ancient_history", "2022-2024", "2025", "2026")
    } == {
        "Ancient_history": 69,
        "2022-2024": 14,
        "2025": 16,
        "2026": 154,
    }
    assert report.counts["merged works"] == 10
    assert report.counts["works created"] == 242  # 253 rows, 11 of them extra sessions
    assert [(o.list_name, o.count) for o in report.over_cap] == [("❤️ Childhood game", 12)]
    assert report.warnings == []

    again = run_import(sessions, REAL_SPREADSHEET, dry_run=False)
    assert (again.created, again.updated, again.skipped) == (0, 0, 253)
