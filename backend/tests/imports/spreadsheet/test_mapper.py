from dataclasses import replace
from datetime import date
from typing import Any

import pytest

from mediary.imports.spreadsheet.mapper import (
    Favourite,
    GameRow,
    SheetSpec,
    group_rows,
    header_columns,
    load_spec,
    map_row,
    release,
    spread_years,
    status_of,
)
from mediary.library.enums import DatePrecision, Status

SPEC = load_spec()
COLUMNS = {
    "title": "B",
    "year": "C",
    "platform": "D",
    "hours": "E",
    "priority": "F",
    "started": "H",
    "finished": "I",
    "dropped": "J",
    "rating": "K",
    "favourite": "L",
    "notes": "M",
}


def mapped(sheet: str = "2026", **cells: Any) -> tuple[GameRow | None, tuple[str, ...]]:
    by_column = {COLUMNS[field]: value for field, value in cells.items()}
    result = map_row(sheet, 7, by_column, COLUMNS, SPEC)
    return result.row, result.warnings


def one(**cells: Any) -> GameRow:
    row, warnings = mapped(**cells)
    assert row is not None
    assert warnings == ()
    return row


def test_spec_lists_the_period_sheets_oldest_first() -> None:
    assert [sheet.name for sheet in SPEC.sheets] == ["Ancient_history", "2022-2024", "2025", "2026"]


def test_header_columns_by_text_with_aliases() -> None:
    header = {"B": "Title", "C": "Year", "D": "Platform", "E": "Hours to finish"}
    header |= {"F": "Priority", "H": "Started", "I": "Finished", "J": "Dropped"}
    header |= {"K": "Rating", "L": "Favourites", "M": "Notes"}
    assert header_columns(header, SPEC.headers) == COLUMNS


def test_header_columns_missing() -> None:
    with pytest.raises(ValueError, match="Notes"):
        header_columns({"B": "Title"}, SPEC.headers)


def test_row_without_title_is_no_row() -> None:
    assert mapped(title="  \n", year=2020.0) == (None, ())


def test_text_normalisation() -> None:
    row = one(title="Harry Potter and the Prisoner of Azkaban\n", platform="PC ")
    assert row.title == "Harry Potter and the Prisoner of Azkaban"
    assert row.platform == "PC"
    assert one(title="Super  Metroid ").key == "super metroid"


@pytest.mark.parametrize(
    ("hours", "expected"),
    [("20", 20.0), ("3.5", 3.5), ("3,5", 3.5), (45.0, 45.0), ("1700", None), (None, None)],
)
def test_hours(hours: object, expected: float | None) -> None:
    assert one(title="X", hours=hours).hours == expected


def test_bad_hours_warns() -> None:
    row, warnings = mapped(title="X", hours="lots")
    assert row is not None and row.hours is None
    assert warnings == ("2026!7: hours 'lots' is not a number; left empty",)


@pytest.mark.parametrize(("year", "expected"), [(2019.0, 2019), ("n/a", None), (None, None)])
def test_year(year: object, expected: int | None) -> None:
    assert one(title="X", year=year).year == expected


def test_release_precision() -> None:
    assert release(2027) == (date(2027, 1, 1), DatePrecision.YEAR)
    assert release(None) == (None, DatePrecision.UNKNOWN)


@pytest.mark.parametrize(("rating", "expected"), [(0.0, None), (None, None), (4.0, 4), (1.0, 1)])
def test_rating(rating: object, expected: int | None) -> None:
    assert one(title="X", rating=rating).rating == expected


@pytest.mark.parametrize("rating", [3.5, 6.0])
def test_bad_rating_warns(rating: float) -> None:
    row, warnings = mapped(title="X", rating=rating)
    assert row is not None and row.rating is None
    assert len(warnings) == 1


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        ({"finished": True}, Status.FINISHED),
        ({"started": True, "dropped": True}, Status.DROPPED),
        ({"dropped": True}, Status.DROPPED),
        ({"started": True}, Status.IN_PROGRESS),
        ({}, Status.BACKLOG),
    ],
)
def test_status(flags: dict[str, bool], expected: Status) -> None:
    full = {"started": False, "finished": False, "dropped": False} | flags
    assert status_of(**full) is expected
    assert one(title="X", **flags).status is expected


def test_status_from_text_checkboxes() -> None:
    assert one(title="X", finished="TRUE").status is Status.FINISHED


@pytest.mark.parametrize(
    ("symbol", "expected"),
    [
        ("🏆", Favourite.ALL_TIME),
        ("❤️", Favourite.PERIOD),
        ("❤", Favourite.PERIOD),
        ("♡", Favourite.NONE),
        (None, Favourite.NONE),
    ],
)
def test_favourite(symbol: str | None, expected: Favourite) -> None:
    assert one(title="X", favourite=symbol).favourite is expected


def test_unknown_favourite_warns() -> None:
    row, warnings = mapped(title="X", favourite="★")
    assert row is not None and row.favourite is Favourite.NONE
    assert len(warnings) == 1


def test_note_keeps_line_breaks() -> None:
    assert one(title="X", notes="  good\nbut long  ").note == "good\nbut long"
    assert one(title="X", notes="   ").note is None


def test_group_rows_merges_in_sheet_order() -> None:
    skyrim_2026 = one(title="The Elder Scrolls V: Skyrim", hours="100", priority=3.0)
    rows = [
        skyrim_2026,
        GameRow(**{**skyrim_2026.__dict__, "sheet": "Ancient_history", "hours": None}),
        GameRow(
            **{**skyrim_2026.__dict__, "sheet": "2022-2024", "title": "the elder scrolls v: skyrim"}
        ),
        one(title="Celeste"),
    ]
    groups, warnings = group_rows(rows, SPEC.sheets)

    assert warnings == []
    assert [group.key for group in groups] == ["the elder scrolls v: skyrim", "celeste"]
    skyrim = groups[0]
    assert [row.sheet for row in skyrim.rows] == ["Ancient_history", "2022-2024", "2026"]
    assert skyrim.latest is skyrim_2026
    assert skyrim.hours == 100.0
    assert skyrim.priority == 3


def test_group_rows_skips_a_repeat_within_a_sheet() -> None:
    first = one(title="Celeste")
    repeat = GameRow(**{**first.__dict__, "row": 9})
    groups, warnings = group_rows([first, repeat], SPEC.sheets)

    assert groups[0].rows == (first,)
    assert warnings == ["2026!9: 'Celeste' repeats 2026!7; skipped"]


def test_spread_years_splits_a_sheet_evenly_by_title() -> None:
    """Round 3: the undated "2022-2024" sheet goes 5 / 5 / 4 over 2022, 2023, 2024."""
    sheet = next(sheet for sheet in SPEC.sheets if sheet.name == "2022-2024")
    rows = [
        replace(one(title=f"Game {letter}"), sheet="2022-2024")
        for letter in "NMLKJIHGFEDCBA"  # 14 rows, out of order
    ]
    groups, _ = group_rows(rows, SPEC.sheets)

    years = spread_years(groups, sheet)

    by_year = [sorted(k for k, y in years.items() if y == year) for year in (2022, 2023, 2024)]
    assert [len(keys) for keys in by_year] == [5, 5, 4]
    assert by_year[0][0] == "2022-2024:game a" and by_year[2][-1] == "2022-2024:game n"
    assert spread_years(groups, SPEC.sheets[-1]) == {}  # a one-year sheet spreads nothing


def test_a_sheet_takes_exactly_one_of_year_years_period() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        SheetSpec(name="x", year=2025, years=(2025, 2026))
