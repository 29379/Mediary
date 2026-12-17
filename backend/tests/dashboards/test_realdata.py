"""Top-N per release year against the real spreadsheet's `Yearly_Favourites` (skipped when
local_files/Gaming backlog.xlsx is absent).

The sheet is a Google Sheets export: `Yearly_Favourites` keeps its formula but not its
results, so the expected order is rebuilt from that formula over the `Data` sheet's cached
values: rows whose title is the newest (`NewestTitle`) and that were started, finished or
dropped, by FavRank ↑, Rating ↓, StatusRank ↑, Title ↑, top 5 per release year.

The sample years have no replays. With replays the two differ on purpose: the sheet only sees a
title's newest row (a queued replay hides the game; an older ❤️ is forgotten), while Mediary
ranks an ENTRY by its whole history (any played SESSION, any PERIOD's ❤️).
"""

from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from mediary.config.settings import REPO_ROOT
from mediary.dashboards.facts import load_facts
from mediary.dashboards.queries import PeriodMode, Scope, top_by_year
from mediary.imports.spreadsheet import run_import
from mediary.imports.spreadsheet.reader import CellValue, open_workbook
from mediary.library.enums import Medium
from mediary.library.seed import seed_platforms

REAL_SPREADSHEET = REPO_ROOT / "local_files" / "Gaming backlog.xlsx"
SAMPLE_YEARS = (2019, 2023, 2025)  # with 🏆, ❤️ and plain rows; no replays
TOP_N = 5


def _number(value: CellValue | None) -> float:
    return value if isinstance(value, float) else 0.0


def sheet_top(path: Path, year: int) -> list[str]:
    """`Yearly_Favourites` for one release year, from the `Data` sheet (columns: C Title,
    D Year, I/J/K Started/Finished/Dropped, L Rating, N FavRank, O StatusRank, P NewestTitle)."""
    with open_workbook(path) as workbook:
        rows = [row.cells for row in workbook.rows("Data") if row.number > 1]
    kept = [
        cells
        for cells in rows
        if cells.get("C")
        and cells.get("P") is True
        and any(cells.get(column) is True for column in "IJK")
        and cells.get("D") == float(year)
    ]
    kept.sort(
        key=lambda c: (
            _number(c.get("N")),
            -_number(c.get("L")),
            _number(c.get("O")),
            str(c["C"]).strip().casefold(),
        )
    )
    return [str(cells["C"]).strip() for cells in kept[:TOP_N]]


@pytest.mark.realdata
def test_top_by_release_year_matches_yearly_favourites(
    sessions: sessionmaker[Session],
) -> None:
    with sessions.begin() as db:
        seed_platforms(db)
    run_import(sessions, REAL_SPREADSHEET, dry_run=False)

    with sessions() as db:
        facts = load_facts(db, Medium.GAME)
    for year in SAMPLE_YEARS:
        [top] = top_by_year(facts, Scope(PeriodMode.RELEASE, year=year), TOP_N)
        expected = sheet_top(REAL_SPREADSHEET, year)
        assert len(expected) == TOP_N
        assert [item.title for item in top.items] == expected, year
