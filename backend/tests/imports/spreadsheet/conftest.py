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
# Pictures per sheet: (sheet row number as shown, 1-based; image bytes).
type Images = Mapping[str, Sequence[tuple[int, bytes]]]
type MakeXlsx = Callable[..., Path]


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


DRAWING_NS = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
DRAWINGML_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _drawing_xml(rel: str, anchors: Sequence[tuple[int, str]]) -> str:
    """oneCellAnchors as Google Sheets writes them, plus a picture-less shape to be ignored."""
    body = "".join(
        f"<xdr:oneCellAnchor><xdr:from><xdr:col>0</xdr:col><xdr:colOff>0</xdr:colOff>"
        f"<xdr:row>{row - 1}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>"
        f'<xdr:ext cx="1714500" cy="1285875"/><xdr:pic><xdr:nvPicPr>'
        f'<xdr:cNvPr id="0" name="x.png"/><xdr:cNvPicPr/></xdr:nvPicPr><xdr:blipFill>'
        f'<a:blip r:embed="{rel_id}"/></xdr:blipFill><xdr:spPr/></xdr:pic>'
        f"<xdr:clientData/></xdr:oneCellAnchor>"
        for row, rel_id in anchors
    )
    shape = (
        "<xdr:twoCellAnchor><xdr:from><xdr:col>3</xdr:col><xdr:colOff>0</xdr:colOff>"
        "<xdr:row>1</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from><xdr:to><xdr:col>4</xdr:col>"
        "<xdr:colOff>0</xdr:colOff><xdr:row>2</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>"
        "<xdr:sp/><xdr:clientData/></xdr:twoCellAnchor>"
    )
    return (
        f'<xdr:wsDr xmlns:xdr="{DRAWING_NS}" xmlns:a="{DRAWINGML_NS}" xmlns:r="{rel}">'
        f"{body}{shape}</xdr:wsDr>"
    )


def write_xlsx(path: Path, sheets: Mapping[str, Rows], images: Images | None = None) -> Path:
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
        media = 1
        for i, name in enumerate(sheets):
            pictures = (images or {}).get(name, ())
            if not pictures:
                continue
            sheet_part = f"sheet{count - i}.xml"
            drawing = f"drawing{i + 1}.xml"
            archive.writestr(
                f"xl/worksheets/_rels/{sheet_part}.rels",
                f'<Relationships xmlns="{pkg}">'
                f'<Relationship Id="rIdL" Type="{rel}/hyperlink" Target="https://x.test" '
                f'TargetMode="External"/>'
                f'<Relationship Id="rIdD" Type="{rel}/drawing" Target="../drawings/{drawing}"/>'
                f"</Relationships>",
            )
            anchors: list[tuple[int, str]] = []
            drawing_rels: list[str] = []
            for number, (row, data) in enumerate(pictures, start=1):
                media += 1
                archive.writestr(f"xl/media/image{media}.png", data)
                anchors.append((row, f"rId{number}"))
                drawing_rels.append(
                    f'<Relationship Id="rId{number}" Type="{rel}/image" '
                    f'Target="../media/image{media}.png"/>'
                )
            archive.writestr(f"xl/drawings/{drawing}", _drawing_xml(rel, anchors))
            archive.writestr(
                f"xl/drawings/_rels/{drawing}.rels",
                f'<Relationships xmlns="{pkg}">{"".join(drawing_rels)}</Relationships>',
            )
    return path


@pytest.fixture
def row() -> Callable[..., list[Cell]]:
    """`game(...)`: builds one period-sheet row."""
    return game


@pytest.fixture
def make_xlsx(tmp_path: Path) -> MakeXlsx:
    """Write a workbook of {sheet name: rows}; period sheets get the standard header.
    `images` anchors pictures to sheet rows (row 2 = the first data row)."""
    counter = iter(range(1000))

    def make(sheets: Mapping[str, Rows], images: Images | None = None) -> Path:
        with_headers = {name: [HEADER, *rows] for name, rows in sheets.items()}
        return write_xlsx(tmp_path / f"book{next(counter)}.xlsx", with_headers, images)

    return make
