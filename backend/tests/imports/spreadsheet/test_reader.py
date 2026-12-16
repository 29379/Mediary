import zipfile
from pathlib import Path
from typing import Any

import pytest

from mediary.imports.spreadsheet.reader import SpreadsheetError, column_letters, open_workbook

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"


def test_column_letters() -> None:
    assert [column_letters(i) for i in (0, 12, 25, 26, 27, 701, 702)] == [
        "A",
        "M",
        "Z",
        "AA",
        "AB",
        "ZZ",
        "AAA",
    ]


def test_sheets_resolve_through_rels(make_xlsx: Any, row: Any) -> None:
    path = make_xlsx({"2025": [row("Hades")], "2026": [row("Celeste"), row("Tunic")]})

    with open_workbook(path) as workbook:
        assert workbook.sheet_names == ["2025", "2026"]
        titles = [r.cells["B"] for r in workbook.rows("2026")][1:]
        assert titles == ["Celeste", "Tunic"]
        assert [r.cells["B"] for r in workbook.rows("2025")][1:] == ["Hades"]


def _raw_workbook(path: Path, sheet_body: str, shared: str) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{MAIN}" xmlns:r="{REL}"><sheets>'
            '<sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            f'<Relationships xmlns="{PKG}">'
            f'<Relationship Id="rId1" Type="{REL}/worksheet" Target="/xl/worksheets/s.xml"/>'
            f'<Relationship Id="rId2" Type="{REL}/sharedStrings" Target="strings.xml"/>'
            "</Relationships>",
        )
        archive.writestr("xl/strings.xml", f'<sst xmlns="{MAIN}">{shared}</sst>')
        archive.writestr(
            "xl/worksheets/s.xml",
            f'<worksheet xmlns="{MAIN}"><sheetData>{sheet_body}</sheetData></worksheet>',
        )
    return path


def test_cell_types(tmp_path: Path) -> None:
    shared = (
        "<si><t>plain</t></si><si><r><t>rich </t></r><r><t>text</t></r><rPh><t>skip</t></rPh></si>"
    )
    body = (
        '<row r="3">'
        '<c r="A3" t="s"><v>0</v></c>'
        '<c r="B3" t="s"><v>1</v></c>'
        '<c r="C3"><v>2024.0</v></c>'
        '<c r="D3" t="b"><v>1</v></c>'
        '<c r="E3" t="b"><v>0</v></c>'
        '<c r="F3" t="e"><v>#N/A</v></c>'
        '<c r="G3" t="str"><f>A1</f><v>formula</v></c>'
        '<c r="H3" t="inlineStr"><is><t>inline</t></is></c>'
        '<c r="I3"/>'
        "</row>"
        '<row r="4"><c r="A4"/></row>'
    )
    path = _raw_workbook(tmp_path / "raw.xlsx", body, shared)

    with open_workbook(path) as workbook:
        rows = list(workbook.rows("S"))

    assert len(rows) == 1  # the empty row 4 is skipped
    assert rows[0].number == 3
    assert rows[0].cells == {
        "A": "plain",
        "B": "rich text",
        "C": 2024.0,
        "D": True,
        "E": False,
        "G": "formula",
        "H": "inline",
    }


def test_media_is_never_opened(make_xlsx: Any, row: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    path = make_xlsx({"2026": [row("Celeste")]})
    opened: list[str] = []
    original = zipfile.ZipFile.open

    def spy(self: zipfile.ZipFile, name: Any, *args: Any, **kwargs: Any) -> Any:
        opened.append(name if isinstance(name, str) else name.filename)
        return original(self, name, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, "open", spy)
    with open_workbook(path) as workbook:
        list(workbook.rows("2026"))

    assert opened
    assert not [name for name in opened if name.startswith("xl/media")]


def test_missing_sheet(make_xlsx: Any, row: Any) -> None:
    path = make_xlsx({"2026": [row("Celeste")]})
    with open_workbook(path) as workbook, pytest.raises(SpreadsheetError):
        list(workbook.rows("2030"))


def test_not_a_workbook(tmp_path: Path) -> None:
    path = tmp_path / "fake.xlsx"
    path.write_text("hello")
    with pytest.raises(SpreadsheetError), open_workbook(path):
        pass
