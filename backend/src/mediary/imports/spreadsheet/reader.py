"""A minimal streaming .xlsx reader: zipfile + ElementTree, standard library only.

Sheets are found by name through the workbook relationships. Shared strings are read once,
sheet rows are streamed with iterparse, and nothing under xl/media is ever opened.
"""

import posixpath
import re
import zipfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO
from xml.etree import ElementTree as ET

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
SHARED_STRINGS_TYPE = REL_NS + "/sharedStrings"

_ROW = f"{{{MAIN_NS}}}row"
_CELL = f"{{{MAIN_NS}}}c"
_VALUE = f"{{{MAIN_NS}}}v"
_TEXT = f"{{{MAIN_NS}}}t"
_RUN = f"{{{MAIN_NS}}}r"
_INLINE = f"{{{MAIN_NS}}}is"
_SHARED_ITEM = f"{{{MAIN_NS}}}si"
_COLUMN = re.compile(r"[A-Z]+")

# A cell as read: text, number, checkbox (bool) or empty / error (None).
type CellValue = str | float | bool | None


class SpreadsheetError(ValueError):
    """The file is not a readable .xlsx workbook, or a sheet is missing."""


@dataclass(frozen=True)
class SheetRow:
    number: int  # 1-based, as shown in the spreadsheet
    cells: Mapping[str, CellValue]  # by column letter; empty cells are left out


def column_letters(index: int) -> str:
    """0 → A, 25 → Z, 26 → AA."""
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def _text_of(item: ET.Element) -> str:
    """The text of a shared or inline string: plain <t> or rich-text runs (phonetics skipped)."""
    parts: list[str] = []
    for child in item:
        if child.tag == _TEXT:
            parts.append(child.text or "")
        elif child.tag == _RUN:
            parts.extend(text.text or "" for text in child.iter(_TEXT))
    return "".join(parts)


def _rels_path(part: str) -> str:
    folder, name = posixpath.split(part)
    return posixpath.join(folder, "_rels", name + ".rels")


def _resolve(base_part: str, target: str) -> str:
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join(posixpath.dirname(base_part), target))


class Workbook:
    """An open workbook. Create it with `open_workbook`."""

    def __init__(self, archive: zipfile.ZipFile) -> None:
        self._archive = archive
        self._sheets, shared_strings_part = self._read_workbook()
        self._strings = self._read_shared_strings(shared_strings_part)

    @property
    def sheet_names(self) -> list[str]:
        return list(self._sheets)

    def rows(self, sheet_name: str) -> Iterator[SheetRow]:
        """Stream the non-empty rows of a sheet, in order."""
        part = self._sheets.get(sheet_name)
        if part is None:
            raise SpreadsheetError(f"the workbook has no sheet named {sheet_name!r}")
        with self._open(part) as stream:
            previous = 0
            for _, element in ET.iterparse(stream, events=("end",)):
                if element.tag != _ROW:
                    continue
                number = int(element.get("r") or previous + 1)
                previous = number
                cells = self._cells(element)
                element.clear()
                if cells:
                    yield SheetRow(number=number, cells=cells)

    def _open(self, part: str) -> IO[bytes]:
        try:
            return self._archive.open(part)
        except KeyError as error:
            raise SpreadsheetError(f"the workbook part {part} is missing") from error

    def _parse(self, part: str) -> ET.Element:
        with self._open(part) as stream:
            return ET.parse(stream).getroot()

    def _read_workbook(self) -> tuple[dict[str, str], str | None]:
        """Sheet name → worksheet part, plus the shared strings part (if any)."""
        workbook_part = "xl/workbook.xml"
        targets: dict[str, tuple[str, str]] = {
            rel.get("Id", ""): (rel.get("Type", ""), rel.get("Target", ""))
            for rel in self._parse(_rels_path(workbook_part))
        }
        sheets: dict[str, str] = {}
        for sheet in self._parse(workbook_part).iter(f"{{{MAIN_NS}}}sheet"):
            _, target = targets.get(sheet.get(f"{{{REL_NS}}}id", ""), ("", ""))
            if target:
                sheets[sheet.get("name", "")] = _resolve(workbook_part, target)
        shared = next(
            (target for kind, target in targets.values() if kind == SHARED_STRINGS_TYPE), None
        )
        return sheets, _resolve(workbook_part, shared) if shared else None

    def _read_shared_strings(self, part: str | None) -> list[str]:
        if part is None:
            return []
        strings: list[str] = []
        with self._open(part) as stream:
            for _, element in ET.iterparse(stream, events=("end",)):
                if element.tag == _SHARED_ITEM:
                    strings.append(_text_of(element))
                    element.clear()
        return strings

    def _cells(self, row: ET.Element) -> dict[str, CellValue]:
        cells: dict[str, CellValue] = {}
        for index, cell in enumerate(row.iter(_CELL)):
            reference = cell.get("r")
            match = _COLUMN.match(reference) if reference else None
            column = match.group() if match else column_letters(index)
            value = self._value(cell)
            if value is not None:
                cells[column] = value
        return cells

    def _value(self, cell: ET.Element) -> CellValue:
        kind = cell.get("t", "n")
        if kind == "inlineStr":
            inline = cell.find(_INLINE)
            return _text_of(inline) if inline is not None else None
        raw = cell.findtext(_VALUE)
        if raw is None or kind == "e":
            return None
        if kind == "s":
            return self._strings[int(raw)]
        if kind == "b":
            return raw.strip() == "1"
        if kind in ("str", "d"):
            return raw
        try:
            return float(raw)
        except ValueError:
            return raw


@contextmanager
def open_workbook(path: Path) -> Iterator[Workbook]:
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as error:
        raise SpreadsheetError(f"{path.name} is not a readable .xlsx file: {error}") from error
    with archive:
        yield Workbook(archive)
