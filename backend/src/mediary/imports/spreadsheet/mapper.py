"""Pure mapping of spreadsheet rows to import records: normalisation, status, HoF, merging.

No database access. The layout (headers, sheets, symbols) comes from defaults/spreadsheet.toml.
"""

import tomllib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from functools import cache
from importlib import resources
from typing import Self

from pydantic import BaseModel, ConfigDict, model_validator

from mediary.imports.spreadsheet.reader import CellValue
from mediary.library.enums import DatePrecision, Status

_VARIATION_SELECTOR = "️"  # "❤️" vs "❤"


class SheetSpec(BaseModel):
    """One period sheet: the yearly PERIOD `year`, the custom PERIOD `period`, or several
    yearly PERIODS `years` that the sheet's rows are spread over evenly (`spread_years`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    year: int | None = None
    years: tuple[int, ...] | None = None
    period: str | None = None
    start: date | None = None
    end: date | None = None

    @model_validator(mode="after")
    def _one_period(self) -> Self:
        given = [value for value in (self.year, self.years, self.period) if value is not None]
        if len(given) != 1:
            raise ValueError(f"sheet {self.name}: give exactly one of `year`, `years`, `period`")
        if self.period is None and (self.start or self.end):
            raise ValueError(f"sheet {self.name}: a yearly period takes no start/end")
        if self.years is not None and not self.years:
            raise ValueError(f"sheet {self.name}: `years` is empty")
        return self


class FavouriteSymbols(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    all_time: str
    period: str
    none: tuple[str, ...]


class Headers(BaseModel):
    """Accepted header texts per field."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: tuple[str, ...]
    year: tuple[str, ...]
    platform: tuple[str, ...]
    hours: tuple[str, ...]
    priority: tuple[str, ...]
    started: tuple[str, ...]
    finished: tuple[str, ...]
    dropped: tuple[str, ...]
    rating: tuple[str, ...]
    favourite: tuple[str, ...]
    notes: tuple[str, ...]


class SpreadsheetSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    placeholder_hours: float
    unknown_years: tuple[str, ...]
    rating_scale: tuple[int, int]
    favourites: FavouriteSymbols
    headers: Headers
    sheets: tuple[SheetSpec, ...]


@cache
def load_spec() -> SpreadsheetSpec:
    text = (
        resources.files("mediary.imports.spreadsheet")
        .joinpath("defaults/spreadsheet.toml")
        .read_text("utf-8")
    )
    return SpreadsheetSpec.model_validate(tomllib.loads(text))


class Favourite(StrEnum):
    NONE = "none"
    PERIOD = "period"  # ❤️ → PERIOD FAVOURITES
    ALL_TIME = "all_time"  # 🏆 → ALL-TIME LIST


@dataclass(frozen=True)
class GameRow:
    """One normalised period-sheet row."""

    sheet: str
    row: int
    title: str
    year: int | None
    platform: str | None
    hours: float | None  # None = unknown (empty or the placeholder)
    priority: int | None
    status: Status
    rating: int | None  # on the sheet's scale; None = not rated
    favourite: Favourite
    note: str | None

    @property
    def key(self) -> str:
        return title_key(self.title)

    @property
    def source_key(self) -> str:
        """The row's identity across re-runs: (sheet, normalised title)."""
        return f"{self.sheet}:{self.key}"

    @property
    def location(self) -> str:
        return f"{self.sheet}!{self.row}"


@dataclass(frozen=True)
class GameGroup:
    """The rows of one title across sheets, oldest sheet first: one WORK / ENTRY."""

    key: str
    rows: tuple[GameRow, ...]

    @property
    def latest(self) -> GameRow:
        return self.rows[-1]

    def latest_value[T](self, values: Iterable[T | None]) -> T | None:
        known = [value for value in values if value is not None]
        return known[-1] if known else None

    @property
    def year(self) -> int | None:
        return self.latest_value(row.year for row in self.rows)

    @property
    def hours(self) -> float | None:
        return self.latest_value(row.hours for row in self.rows)

    @property
    def priority(self) -> int | None:
        return self.latest_value(row.priority for row in self.rows)


@dataclass(frozen=True)
class MappedRow:
    row: GameRow | None  # None for a row without a title
    warnings: tuple[str, ...] = ()


def clean_text(value: CellValue) -> str | None:
    """Text with surrounding and repeated whitespace (incl. newlines) removed; None if empty."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float):
        value = format(value, "g")
    text = " ".join(value.split())
    return text or None


def title_key(title: str) -> str:
    return " ".join(title.split()).casefold()


def release(year: int | None) -> tuple[date | None, DatePrecision]:
    """A known year → 1 Jan with year precision. A future or unknown one makes it UNRELEASED."""
    if year is None:
        return None, DatePrecision.UNKNOWN
    return date(year, 1, 1), DatePrecision.YEAR


def status_of(*, started: bool, finished: bool, dropped: bool) -> Status:
    """Finished → finished; Dropped (incl. Started+Dropped) → dropped; Started → in progress."""
    if finished:
        return Status.FINISHED
    if dropped:
        return Status.DROPPED
    if started:
        return Status.IN_PROGRESS
    return Status.BACKLOG


def header_columns(header: Mapping[str, CellValue], headers: Headers) -> dict[str, str]:
    """Field name → column letter, found by header text. Raises if a column is missing."""
    by_text = {text: column for column, value in header.items() if (text := clean_text(value))}
    columns: dict[str, str] = {}
    missing: list[str] = []
    for field, accepted in headers.model_dump().items():
        column = next((by_text[text] for text in accepted if text in by_text), None)
        if column is None:
            missing.append(" / ".join(accepted))
        else:
            columns[field] = column
    if missing:
        raise ValueError(f"missing column(s): {', '.join(missing)}")
    return columns


class _RowParser:
    def __init__(self, spec: SpreadsheetSpec, location: str) -> None:
        self.spec = spec
        self.location = location
        self.warnings: list[str] = []

    def warn(self, message: str) -> None:
        self.warnings.append(f"{self.location}: {message}")

    def number(self, value: CellValue, field: str) -> float | None:
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, float):
            return value
        text = value.strip().replace(",", ".")
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            self.warn(f"{field} {value!r} is not a number; left empty")
            return None

    def whole(self, value: CellValue, field: str, low: int, high: int) -> int | None:
        number = self.number(value, field)
        if number is None:
            return None
        if not number.is_integer() or not low <= number <= high:
            self.warn(f"{field} {value!r} is not a whole number {low}-{high}; left empty")
            return None
        return int(number)

    def year(self, value: CellValue) -> int | None:
        if isinstance(value, str) and value.strip().casefold() in self.spec.unknown_years:
            return None
        return self.whole(value, "year", 1, 9999)

    def hours(self, value: CellValue) -> float | None:
        hours = self.number(value, "hours")
        if hours is None or hours == self.spec.placeholder_hours:
            return None
        if hours < 0:
            self.warn(f"hours {value!r} is negative; left empty")
            return None
        return hours

    def rating(self, value: CellValue) -> int | None:
        low, high = self.spec.rating_scale
        number = self.number(value, "rating")
        if number is None or number == 0:
            return None
        return self.whole(value, "rating", low, high)

    def checked(self, value: CellValue) -> bool:
        if isinstance(value, str):
            return value.strip().casefold() == "true"
        return bool(value)

    def favourite(self, value: CellValue) -> Favourite:
        text = (clean_text(value) or "").replace(_VARIATION_SELECTOR, "")
        symbols = self.spec.favourites
        if text == symbols.all_time.replace(_VARIATION_SELECTOR, ""):
            return Favourite.ALL_TIME
        if text == symbols.period.replace(_VARIATION_SELECTOR, ""):
            return Favourite.PERIOD
        if text and text not in symbols.none:
            self.warn(f"unknown favourite {text!r}; imported as none")
        return Favourite.NONE


def map_row(
    sheet: str,
    number: int,
    cells: Mapping[str, CellValue],
    columns: Mapping[str, str],
    spec: SpreadsheetSpec,
) -> MappedRow:
    """Normalise one data row. A row without a title is no row (e.g. an empty template row)."""

    def cell(field: str) -> CellValue:
        return cells.get(columns[field])

    title = clean_text(cell("title"))
    if title is None:
        return MappedRow(row=None)
    parser = _RowParser(spec, f"{sheet}!{number}")
    row = GameRow(
        sheet=sheet,
        row=number,
        title=title,
        year=parser.year(cell("year")),
        platform=clean_text(cell("platform")),
        hours=parser.hours(cell("hours")),
        priority=parser.whole(cell("priority"), "priority", 1, 10),
        status=status_of(
            started=parser.checked(cell("started")),
            finished=parser.checked(cell("finished")),
            dropped=parser.checked(cell("dropped")),
        ),
        rating=parser.rating(cell("rating")),
        favourite=parser.favourite(cell("favourite")),
        note=clean_note(cell("notes")),
    )
    return MappedRow(row=row, warnings=tuple(parser.warnings))


def clean_note(value: CellValue) -> str | None:
    """Notes keep their line breaks; only surrounding whitespace is removed."""
    if not isinstance(value, str):
        return clean_text(value)
    return value.strip() or None


def group_rows(
    rows: Iterable[GameRow], sheets: Sequence[SheetSpec]
) -> tuple[list[GameGroup], list[str]]:
    """Merge rows by normalised title into groups, oldest sheet first.

    A title repeated within one sheet keeps its first row; the rest are reported.
    """
    order = {sheet.name: index for index, sheet in enumerate(sheets)}
    by_key: dict[str, dict[str, GameRow]] = {}
    warnings: list[str] = []
    for row in rows:
        per_sheet = by_key.setdefault(row.key, {})
        first = per_sheet.get(row.sheet)
        if first is not None:
            warnings.append(f"{row.location}: {row.title!r} repeats {first.location}; skipped")
            continue
        per_sheet[row.sheet] = row
    groups = [
        GameGroup(key=key, rows=tuple(sorted(per_sheet.values(), key=lambda r: order[r.sheet])))
        for key, per_sheet in by_key.items()
    ]
    return groups, warnings


def spread_years(groups: Iterable[GameGroup], sheet: SheetSpec) -> dict[str, int]:
    """The year each row of a `years` sheet goes to: its rows in normalised-title order, split
    into even consecutive chunks, one per year (14 rows over 3 years → 5 / 5 / 4). The sheet
    has no dates, so this only gives the shape (owner's decision, 20/12/2026)."""
    if sheet.years is None:
        return {}
    keys = sorted(
        row.source_key for group in groups for row in group.rows if row.sheet == sheet.name
    )
    count = len(sheet.years)
    return {key: sheet.years[index * count // len(keys)] for index, key in enumerate(keys)}
