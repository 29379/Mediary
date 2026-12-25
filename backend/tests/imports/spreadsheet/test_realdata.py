"""The real games spreadsheet (skipped when local_files/Gaming backlog.xlsx is absent)."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mediary.config import Settings
from mediary.config.settings import REPO_ROOT
from mediary.covers.models import Cover
from mediary.covers.storage import CoverStore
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
    # Stage 45: caps follow what was played in each PERIOD (step 4, min 1, max 10).
    assert [(o.list_name, o.count, o.cap) for o in report.over_cap] == [
        ("❤️ Childhood game", 12, 10),
        ("❤️ 2024 game", 2, 1),
        ("❤️ 2025 game", 5, 4),
    ]
    assert report.warnings == []

    again = run_import(sessions, REAL_SPREADSHEET, dry_run=False)
    assert (again.created, again.updated, again.skipped) == (0, 0, 253)


@pytest.mark.realdata
def test_real_spreadsheet_covers(sessions: sessionmaker[Session], settings: Settings) -> None:
    store = CoverStore.for_data_dir(settings.data_dir)
    with sessions.begin() as db:
        seed_platforms(db)

    report = run_import(sessions, REAL_SPREADSHEET, dry_run=False, covers=store)

    # Every anchored picture sits on an imported row; none is left unmapped.
    assert {
        sheet: report.counts[f"covers {sheet}"]
        for sheet in ("Ancient_history", "2022-2024", "2025", "2026")
    } == {"Ancient_history": 69, "2022-2024": 14, "2025": 16, "2026": 154}
    assert "covers unmapped" not in report.counts
    # 253 pictures → 244 (entry, image) pairs from 242 distinct images; 9 rows of merged
    # entries repeat a picture their entry already has.
    assert report.counts["covers added"] == 244
    assert report.counts["covers unchanged"] == 9
    assert len(list((store.root / "orig").iterdir())) == 242
    with sessions() as db:
        current = db.scalars(select(Cover).where(Cover.current)).all()
        assert len(current) == len({cover.entry_id for cover in current}) == 242
