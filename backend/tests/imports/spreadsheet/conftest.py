"""A tiny .xlsx writer (stdlib zipfile) for synthetic spreadsheet fixtures."""

import zipfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from mediary.imports.spreadsheet.reader import column_letters

HEADER = [
    ".",
    "Title",
    "Year",
    "Platform",
    "Hours to finish",
    "Priority",
    "Total Points",
    "Started",
    "Finished",
    "Dropped",
    "Rating",
    "Favourite",
    "Notes",
]

# A cell for the builder: str → shared string, bool → checkbox, number, None → empty.
type Cell = str | float | bool | None
type Rows = Sequence[Sequence[Cell]]
type MakeXlsx = Callable[[Mapping[str, Rows]], Path]


def game(
    title: str,
    year: Cell = 2020.0,
    platform: Cell = "PC",
    hours: Cell = "10",
    priority: Cell = 5.0,
    *,
    started: bool = False,
    finished: bool = False,
    dropped: bool = False,
    rating: Cell = 0.0,
    favourite: Cell = "♡",
    note: Cell = None,
) -> list[Cell]:
    """A period-sheet row in the real column layout (A = image, G = Total Points)."""
    return [
        None,
        title,
        year,
        platform,
        hours,
        priority,
        0.0,
        started,
        finished,
        dropped,
        rating,
        favourite,
        note,
    ]


def _cell_xml(reference: str, value: Cell, strings: dict[str, int]) -> str:
    if value is None:
        return f'<c r="{reference}"/>'
    if isinstance(value, bool):
        return f'<c r="{reference}" t="b"><v>{int(value)}</v></c>'
    if isinstance(value, str):
        index = strings.setdefault(value, len(strings))
        return f'<c r="{reference}" t="s"><v>{index}</v></c>'
    return f'<c r="{reference}"><v>{value}</v></c>'


def write_xlsx(path: Path, sheets: Mapping[str, Rows]) -> Path:
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg = "http://schemas.openxmlformats.org/package/2006/relationships"
    strings: dict[str, int] = {}
    sheet_xml: list[str] = []
    for rows in sheets.values():
        body = "".join(
            f'<row r="{number}">'
            + "".join(
                _cell_xml(f"{column_letters(index)}{number}", value, strings)
                for index, value in enumerate(row)
            )
            + "</row>"
            for number, row in enumerate(rows, start=1)
        )
        sheet_xml.append(f'<worksheet xmlns="{main}"><sheetData>{body}</sheetData></worksheet>')
    # Sheet files are numbered in reverse so names must be resolved through the rels.
    count = len(sheet_xml)
    workbook = (
        f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>'
        + "".join(
            f'<sheet name="{escape(name)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>'
            for i, name in enumerate(sheets)
        )
        + "</sheets></workbook>"
    )
    rels = (
        f'<Relationships xmlns="{pkg}">'
        + "".join(
            f'<Relationship Id="rId{i + 1}" Type="{rel}/worksheet" '
            f'Target="worksheets/sheet{count - i}.xml"/>'
            for i in range(count)
        )
        + f'<Relationship Id="rIdS" Type="{rel}/sharedStrings" Target="sharedStrings.xml"/>'
        + "</Relationships>"
    )
    shared = (
        f'<sst xmlns="{main}">'
        + "".join(f"<si><t>{escape(text)}</t></si>" for text in strings)
        + "</sst>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", rels)
        archive.writestr("xl/sharedStrings.xml", shared)
        for i, xml in enumerate(sheet_xml):
            archive.writestr(f"xl/worksheets/sheet{count - i}.xml", xml)
        archive.writestr("xl/media/image1.png", b"not really a png")
    return path


@pytest.fixture
def row() -> Callable[..., list[Cell]]:
    """`game(...)`: builds one period-sheet row."""
    return game


@pytest.fixture
def make_xlsx(tmp_path: Path) -> MakeXlsx:
    """Write a workbook of {sheet name: rows}; period sheets get the standard header."""
    counter = iter(range(1000))

    def make(sheets: Mapping[str, Rows]) -> Path:
        with_headers = {name: [HEADER, *rows] for name, rows in sheets.items()}
        return write_xlsx(tmp_path / f"book{next(counter)}.xlsx", with_headers)

    return make
