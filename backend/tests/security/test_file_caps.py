"""File caps for importers: size, ZIP entries / sizes, CSV cells, the xlsx shared strings."""

import csv
import zipfile
from pathlib import Path

import pytest

from mediary.imports.letterboxd.reader import LetterboxdError, export_texts
from mediary.imports.spreadsheet.reader import SpreadsheetError, open_workbook
from mediary.security.files import FileLimitError, open_zip, read_capped, set_csv_field_limit
from mediary.security.settings import FileLimits, SecuritySettings, load_security_settings

DEFAULTS = load_security_settings().files


def limits(**values: int) -> FileLimits:
    return DEFAULTS.model_copy(update=values)


def make_zip(path: Path, members: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return path


def test_a_file_over_the_cap_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "big.csv"
    path.write_bytes(b"x" * 101)

    assert read_capped(path, limits(max_file_bytes=101)) == b"x" * 101
    with pytest.raises(FileLimitError, match="larger than 100 bytes"):
        read_capped(path, limits(max_file_bytes=100))


def test_zip_member_count_member_size_and_total_are_capped(tmp_path: Path) -> None:
    many = make_zip(tmp_path / "many.zip", {f"{n}.csv": b"x" for n in range(4)})
    bomb = make_zip(tmp_path / "bomb.zip", {"a.csv": b"\0" * 10_000})  # compresses to ~30 bytes
    pair = make_zip(tmp_path / "pair.zip", {"a.csv": b"x" * 600, "b.csv": b"x" * 600})

    with (
        pytest.raises(FileLimitError, match="more than 3 entries"),
        open_zip(many, limits(max_zip_members=3)),
    ):
        pass
    with (
        open_zip(bomb, limits(max_zip_member_bytes=1_000)) as archive,
        pytest.raises(FileLimitError, match=r"a\.csv in the archive is larger"),
    ):
        archive.read("a.csv")
    with open_zip(pair, limits(max_zip_total_bytes=1_000)) as archive:
        archive.read("a.csv")
        with pytest.raises(FileLimitError, match="unpacks to more"):
            archive.read("b.csv")


def test_a_letterboxd_zip_over_a_cap_is_a_clean_import_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = make_zip(tmp_path / "export.zip", {"diary.csv": b"x" * 2_000})
    small = limits(max_zip_member_bytes=1_000)
    monkeypatch.setattr("mediary.security.files.load_security_settings", lambda: _with(small))

    with pytest.raises(LetterboxdError, match="too large"):
        export_texts(path)


def _with(files: FileLimits) -> SecuritySettings:
    return load_security_settings().model_copy(update={"files": files})


def test_csv_cells_are_capped() -> None:
    set_csv_field_limit(limits(max_csv_field_bytes=10))
    try:
        with pytest.raises(csv.Error, match="field larger than field limit"):
            list(csv.reader(["a," + "x" * 11]))
    finally:
        set_csv_field_limit()


def test_a_bad_shared_string_index_is_a_clean_error(tmp_path: Path) -> None:
    sheet = (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetData><row r="1"><c r="A1" t="s"><v>7</v></c></row></sheetData></worksheet>'
    )
    workbook = (
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="S" r:id="rId1"/></sheets></workbook>'
    )
    rels = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="http://schemas.'
        'openxmlformats.org/officeDocument/2006/relationships/worksheet"/></Relationships>'
    )
    path = make_zip(
        tmp_path / "broken.xlsx",
        {
            "xl/workbook.xml": workbook.encode(),
            "xl/_rels/workbook.xml.rels": rels.encode(),
            "xl/worksheets/sheet1.xml": sheet.encode(),
        },
    )

    with open_workbook(path) as book, pytest.raises(SpreadsheetError, match="shared text '7'"):
        list(book.rows("S"))
