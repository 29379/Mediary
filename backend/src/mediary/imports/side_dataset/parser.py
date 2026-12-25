"""Pure reading of a SIDE DATASET source (the boss .xlsx sheets or a CSV) into plain records.

No database access. The layout (sheet names, header texts, parameter labels) comes from
defaults/fs_bosses.toml. Item rows keep the file's order: per subject it becomes the PLAY ORDER.
"""

import csv
import io
import tomllib
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from mediary.imports.spreadsheet.reader import CellValue, SpreadsheetError, open_workbook
from mediary.security.files import FileLimitError, read_capped, set_csv_field_limit
from mediary.side_datasets.parameters import DatasetParameters, load_defaults


class Sheets(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: str
    dictionary: str


class ItemHeaders(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    subject: tuple[str, ...]
    image: tuple[str, ...]
    name: tuple[str, ...]
    category: tuple[str, ...]
    rating: tuple[str, ...]


class DictionaryHeaders(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    category: tuple[str, ...]
    group: tuple[str, ...]
    source: tuple[str, ...]
    subject: tuple[str, ...]
    short_label: tuple[str, ...]
    parameter: tuple[str, ...]
    value: tuple[str, ...]


class Translations(BaseModel):
    """Sheet DICTIONARY labels → the labels stored (ADR-0020: English). Unknown ones are kept."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    group: dict[str, str] = {}
    source: dict[str, str] = {}


class SideDatasetSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    dataset_name: str
    rating_scale: tuple[int, int]
    zero_unrated: bool
    sheets: Sheets
    headers: ItemHeaders
    dictionary_headers: DictionaryHeaders
    parameters: dict[str, str]  # parameter name → start of its label
    translate: Translations = Translations()


@cache
def load_spec() -> SideDatasetSpec:
    text = (
        resources.files("mediary.imports.side_dataset")
        .joinpath("defaults/fs_bosses.toml")
        .read_text("utf-8")
    )
    spec = SideDatasetSpec.model_validate(tomllib.loads(text))
    unknown = set(spec.parameters) - set(DatasetParameters.model_fields)
    if unknown:
        raise ValueError(f"fs_bosses.toml: unknown parameters {sorted(unknown)}")
    return spec


@dataclass(frozen=True)
class ParsedItem:
    location: str  # e.g. "FS Bosses - Database!12" or "bosses.csv:12"
    subject: str
    name: str
    category: str
    rating: int
    image_path: str | None


@dataclass(frozen=True)
class ParsedSubject:
    label: str
    short_label: str


@dataclass(frozen=True)
class ParsedCategory:
    category: str
    group: str
    source: str


@dataclass
class ParsedDataset:
    """What the file holds. A CSV has no dictionary, subject labels or parameters."""

    items: list[ParsedItem] = field(default_factory=list)
    subjects: list[ParsedSubject] = field(default_factory=list)  # in display order
    dictionary: list[ParsedCategory] = field(default_factory=list)
    parameters: DatasetParameters | None = None
    warnings: list[str] = field(default_factory=list)
    skipped: int = 0  # item rows that could not be read

    def subject_labels(self) -> list[str]:
        return [subject.label for subject in self.subjects]


def _text(value: CellValue) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(value)
    text = " ".join(value.split())
    return text or None


def _number(value: CellValue) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, float):
        return value
    try:
        return float(value.strip().replace(",", "."))
    except ValueError:
        return None


def _columns(
    header: Mapping[str, CellValue], accepted: Mapping[str, tuple[str, ...]]
) -> dict[str, str]:
    """Field → the column whose row-1 text is one of the field's accepted headers."""
    by_text = {
        text.casefold(): column
        for column, value in header.items()
        if (text := _text(value)) is not None
    }
    found: dict[str, str] = {}
    for name, texts in accepted.items():
        column = next((by_text[t.casefold()] for t in texts if t.casefold() in by_text), None)
        if column is not None:
            found[name] = column
    return found


def _item_rows(
    rows: Iterable[tuple[str, Mapping[str, CellValue]]], headers: ItemHeaders, source: str
) -> Iterator[tuple[str, dict[str, CellValue]]]:
    """(location, field → value) for each data row; the first row is the header."""
    iterator = iter(rows)
    first = next(iterator, None)
    if first is None:
        raise SpreadsheetError(f"{source} is empty")
    columns = _columns(first[1], headers.model_dump())
    missing = [name for name in ("subject", "name", "category", "rating") if name not in columns]
    if missing:
        raise SpreadsheetError(f"{source} has no column for: {', '.join(missing)}")
    for location, cells in iterator:
        yield location, {name: cells.get(column) for name, column in columns.items()}


def _parse_item(
    location: str, cells: Mapping[str, CellValue], spec: SideDatasetSpec, parsed: ParsedDataset
) -> ParsedItem | None:
    subject, name = _text(cells.get("subject")), _text(cells.get("name"))
    if subject is None and name is None:
        return None  # a blank row
    category = _text(cells.get("category"))
    rating = _number(cells.get("rating"))
    low, high = spec.rating_scale
    problem = None
    if subject is None or name is None or category is None:
        problem = "needs a subject, a name and a category"
    elif rating is None or not rating.is_integer():
        problem = f"rating {cells.get('rating')!r} is not a whole number"
    elif not (low <= rating <= high or (rating == 0 and spec.zero_unrated)):
        problem = f"rating {int(rating)} is off the scale {low} to {high}"
    if problem is not None or subject is None or name is None or category is None:
        parsed.warnings.append(f"{location}: skipped, {problem}")
        parsed.skipped += 1
        return None
    return ParsedItem(
        location=location,
        subject=subject,
        name=name,
        category=category,
        rating=int(rating or 0),
        image_path=_text(cells.get("image")),
    )


def _add_items(
    rows: Iterable[tuple[str, dict[str, CellValue]]], spec: SideDatasetSpec, parsed: ParsedDataset
) -> None:
    seen: set[tuple[str, str]] = set()
    for location, cells in rows:
        item = _parse_item(location, cells, spec, parsed)
        if item is None:
            continue
        if (item.subject, item.name) in seen:
            parsed.warnings.append(
                f"{location}: skipped, {item.subject} already has an item {item.name!r}"
            )
            parsed.skipped += 1
            continue
        seen.add((item.subject, item.name))
        parsed.items.append(item)


def _parameters(
    rows: Iterable[tuple[str, str, float]], spec: SideDatasetSpec, parsed: ParsedDataset
) -> DatasetParameters:
    values = load_defaults().parameters.model_dump()
    found: set[str] = set()
    for _location, label, value in rows:
        name = next((n for n, start in spec.parameters.items() if label.startswith(start)), None)
        if name is None:
            continue
        values[name] = int(value) if value.is_integer() else value
        found.add(name)
    for name in sorted(set(spec.parameters) - found):
        parsed.warnings.append(f"parameter {name} not found in the sheet; using the default")
    try:
        return DatasetParameters.model_validate(values)
    except ValueError as error:
        raise SpreadsheetError(f"invalid parameters in the dictionary sheet: {error}") from error


def _read_dictionary(
    rows: Iterable[tuple[str, Mapping[str, CellValue]]],
    spec: SideDatasetSpec,
    parsed: ParsedDataset,
) -> None:
    """The three side-by-side tables: categories, subject slots, parameters. A row belongs to
    a table only when it fills all of that table's cells (so notes and spare slots don't)."""
    iterator = iter(rows)
    first = next(iterator, None)
    columns = _columns(first[1], spec.dictionary_headers.model_dump()) if first else {}
    missing = [name for name in DictionaryHeaders.model_fields if name not in columns]
    if missing:
        raise SpreadsheetError(
            f"the sheet {spec.sheets.dictionary} has no column for: {', '.join(missing)}"
        )
    parameters: list[tuple[str, str, float]] = []
    for location, cells in iterator:

        def text(name: str, row: Mapping[str, CellValue] = cells) -> str | None:
            return _text(row.get(columns[name]))

        category, group, source = text("category"), text("group"), text("source")
        if category and group and source:
            group = spec.translate.group.get(group, group)
            source = spec.translate.source.get(source, source)
            parsed.dictionary.append(ParsedCategory(category, group, source))
        subject, short_label = text("subject"), text("short_label")
        if subject and short_label:
            parsed.subjects.append(ParsedSubject(subject, short_label))
        label, value = text("parameter"), _number(cells.get(columns["value"]))
        if label and value is not None:
            parameters.append((location, label, value))
    parsed.parameters = _parameters(parameters, spec, parsed)


def _finish(parsed: ParsedDataset) -> ParsedDataset:
    """Subjects with items but no label row are appended (in item order), with a warning."""
    known = set(parsed.subject_labels())
    for item in parsed.items:
        if item.subject not in known:
            known.add(item.subject)
            parsed.subjects.append(ParsedSubject(item.subject, item.subject))
            if parsed.dictionary or parsed.parameters:  # a CSV has no subject list at all
                parsed.warnings.append(f"{item.subject} has no short label; using its name")
    categories = {entry.category for entry in parsed.dictionary}
    if parsed.dictionary:
        unknown = sorted({item.category for item in parsed.items} - categories)
        for category in unknown:
            parsed.warnings.append(f"category {category!r} is not in the dictionary")
    return parsed


def parse_workbook(path: Path, spec: SideDatasetSpec | None = None) -> ParsedDataset:
    spec = spec or load_spec()
    parsed = ParsedDataset()
    with open_workbook(path) as workbook:
        items = spec.sheets.items
        rows = ((f"{items}!{row.number}", row.cells) for row in workbook.rows(items))
        _add_items(_item_rows(rows, spec.headers, f"the sheet {items}"), spec, parsed)
        dictionary = spec.sheets.dictionary
        _read_dictionary(
            ((f"{dictionary}!{row.number}", row.cells) for row in workbook.rows(dictionary)),
            spec,
            parsed,
        )
    return _finish(parsed)


def parse_csv(path: Path, spec: SideDatasetSpec | None = None) -> ParsedDataset:
    """Item rows only (UTF-8, with or without a BOM; comma or semicolon separated)."""
    spec = spec or load_spec()
    parsed = ParsedDataset()
    set_csv_field_limit()
    try:
        text = read_capped(path).decode("utf-8-sig")
    except (OSError, UnicodeDecodeError, FileLimitError) as error:
        raise SpreadsheetError(f"{path.name} is not a readable UTF-8 CSV file: {error}") from None
    header = text.split("\n", 1)[0]
    delimiter = ";" if header.count(";") > header.count(",") else ","
    # A stream (not split lines) lets a quoted field span line breaks (K.13); the location is
    # the line the row starts on.
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)

    def numbered() -> Iterator[tuple[str, dict[str, str]]]:
        start = 1
        for row in reader:
            yield f"{path.name}:{start}", {str(i): value for i, value in enumerate(row)}
            start = reader.line_num + 1

    rows = numbered()
    _add_items(_item_rows(rows, spec.headers, path.name), spec, parsed)
    return _finish(parsed)


def parse_file(path: Path) -> ParsedDataset:
    if path.suffix.casefold() == ".csv":
        return parse_csv(path)
    return parse_workbook(path)
