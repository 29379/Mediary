"""Reading the generic CSV template (pure, no database; `docs/generic_csv.md`). Columns are
found by header names from `defaults/generic_csv.toml`. Every row is checked as a whole: a
row with any invalid cell is reported (row number + reason) and never half-imported."""

import csv
import io
import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from importlib import resources
from pathlib import Path

from pydantic import BaseModel, ConfigDict, PositiveInt

from mediary.imports.matching import normalise_title
from mediary.library.enums import DatePrecision, Medium, Status
from mediary.library.rules import dates_in_order
from mediary.security.files import FileLimitError, read_capped, set_csv_field_limit
from mediary.security.ids import id_sources, is_valid_id
from mediary.security.settings import load_security_settings

FILE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
DELIMITERS = (",", ";", "\t")


class GenericCsvError(Exception):
    """The file can't be read (no file, too big, too many rows, a required column missing),
    or the import's own settings (file id, scale) are invalid."""


class GenericCsvSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str
    scales: tuple[str, ...]
    default_scale: str
    max_file_bytes: PositiveInt
    max_rows: PositiveInt
    max_text_chars: PositiveInt
    max_note_chars: PositiveInt
    max_ids: PositiveInt
    required: tuple[str, ...]
    columns: dict[str, tuple[str, ...]]
    statuses: dict[Status, tuple[str, ...]]

    def status(self, text: str) -> Status | None:
        folded = _fold(text)
        for status, names in self.statuses.items():
            if folded == _fold(status.value) or folded in (_fold(n) for n in names):
                return status
        return None


@cache
def load_generic_csv_settings() -> GenericCsvSettings:
    path = resources.files("mediary.imports.generic_csv").joinpath("defaults/generic_csv.toml")
    return GenericCsvSettings.model_validate(tomllib.loads(path.read_text("utf-8")))


def _fold(text: str) -> str:
    """Header / value names compared without case, spaces, "_" or "-"."""
    return re.sub(r"[\s_-]+", "", text).casefold()


@dataclass(frozen=True)
class Scale:
    """The rating scale a file declares, e.g. 1-10."""

    low: float
    high: float

    @property
    def label(self) -> str:
        return f"{self.low:g}-{self.high:g}"


def parse_scale(text: str, settings: GenericCsvSettings | None = None) -> Scale:
    settings = settings or load_generic_csv_settings()
    if text not in settings.scales:
        raise GenericCsvError(
            f"unknown rating scale {text!r} (use one of {', '.join(settings.scales)})"
        )
    low, high = text.split("-")
    return Scale(float(low), float(high))


def check_file_id(file_id: str) -> str:
    """The stable name a file's rows are keyed under: letters, digits, "_", "." and "-"."""
    if not FILE_ID.fullmatch(file_id):
        raise GenericCsvError(
            f"invalid file id {file_id[:70]!r}: 1-64 letters, digits, '_', '.' or '-', "
            "starting with a letter or digit"
        )
    return file_id


@dataclass(frozen=True)
class Day:
    """A date at its precision, stored like the app stores one (a year → 1 Jan)."""

    value: date
    precision: DatePrecision


@dataclass(frozen=True)
class CsvRow:
    """One valid row of the file."""

    number: int  # the row's number in the file (the header is row 1)
    key: str  # the explicit `key` column, else medium + normalised title + year
    medium: Medium
    title: str  # the WORK's title: the original title when given, else `title`
    aka: str | None  # the `title` column when an original title differs from it
    polish_title: str | None
    year: int | None
    creator: str | None
    length: float | None  # in the MEDIUM's unit (hours, pages, minutes)
    ids: Mapping[str, str]
    status: Status
    start: Day | None
    finish: Day | None
    period: str | None
    quality: float | None  # on the file's scale
    enjoyment: float | None
    note: str | None
    priority: int | None
    keyed: bool = True  # False: no `key` cell, so `key` is medium + title + year (K.29)


@dataclass(frozen=True)
class InvalidRow:
    number: int
    title: str
    reason: str


@dataclass
class CsvFile:
    rows: list[CsvRow]
    invalid: list[InvalidRow] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class RowError(ValueError):
    """Why a row is skipped."""


def _columns(headers: Sequence[str], settings: GenericCsvSettings) -> dict[str, str]:
    """Column key → the header it is in this file; unknown headers are a warning."""
    by_name = {_fold(header): header for header in headers if header}
    found: dict[str, str] = {}
    for key, names in settings.columns.items():
        header = next((by_name[_fold(n)] for n in names if _fold(n) in by_name), None)
        if header is not None:
            found[key] = header
    missing = [key for key in settings.required if key not in found]
    if missing:
        raise GenericCsvError(
            f"no column for {', '.join(missing)} "
            f"(found: {', '.join(h.strip() for h in headers if h) or 'none'})"
        )
    return found


def _number(text: str, what: str) -> float:
    try:
        return float(text.replace(",", "."))
    except ValueError:
        raise RowError(f"{what} {text[:40]!r} is not a number") from None


def _whole(text: str, what: str, low: int, high: int) -> int:
    value = _number(text, what)
    if not value.is_integer() or not low <= value <= high:
        raise RowError(f"{what} {text[:40]!r} is not a whole number {low}-{high}")
    return int(value)


DATE_FORMS = (
    (re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})"), DatePrecision.DAY),
    (re.compile(r"(\d{4})-(\d{1,2})"), DatePrecision.MONTH),
    (re.compile(r"(\d{4})"), DatePrecision.YEAR),
)
FINER = {DatePrecision.YEAR: 1, DatePrecision.MONTH: 2, DatePrecision.DAY: 3}


def parse_day(text: str, precision_text: str, what: str) -> Day | None:
    """`YYYY-MM-DD`, `YYYY-MM` or `YYYY`; an explicit precision may only be as fine as the
    text or coarser (the date is then cut to it)."""
    precision: DatePrecision | None = None
    if precision_text:
        try:
            precision = DatePrecision(precision_text.casefold())
        except ValueError:
            raise RowError(
                f"{what} precision {precision_text[:20]!r} is not day, month, year or unknown"
            ) from None
    if not text:
        return None
    if precision is DatePrecision.UNKNOWN:
        raise RowError(f"{what} {text[:20]!r} has precision unknown (leave the date empty)")
    for pattern, written in DATE_FORMS:
        found = pattern.fullmatch(text)
        if found is None:
            continue
        parts = [int(part) for part in found.groups()] + [1] * (3 - len(found.groups()))
        try:
            day = date(*parts)
        except ValueError:
            raise RowError(f"{what} {text!r} is not a real date") from None
        precision = precision or written
        if FINER[precision] > FINER[written]:
            raise RowError(f"{what} {text!r} is too coarse for precision {precision.value}")
        if precision is DatePrecision.YEAR:
            day = date(day.year, 1, 1)
        elif precision is DatePrecision.MONTH:
            day = date(day.year, day.month, 1)
        return Day(day, precision)
    raise RowError(f"{what} {text[:20]!r} is not YYYY-MM-DD, YYYY-MM or YYYY")


def parse_ids(text: str, settings: GenericCsvSettings) -> dict[str, str]:
    """`source:id;source:id`: each SOURCE once, a known SOURCE, an ID passing its pattern."""
    known = set(id_sources())
    ids: dict[str, str] = {}
    parts = [part.strip() for part in text.split(";") if part.strip()]
    if len(parts) > settings.max_ids:
        raise RowError(f"more than {settings.max_ids} external IDs")
    for part in parts:
        source, sep, value = part.partition(":")
        source, value = source.strip().casefold(), value.strip()
        if not sep or not source or not value:
            raise RowError(f"external ID {part[:60]!r} is not source:id")
        if source not in known:
            raise RowError(f"unknown external ID source {source[:40]!r}")
        if source in ids:
            raise RowError(f"two {source} IDs")
        if not is_valid_id(source, value):
            raise RowError(f"invalid {source} ID {value[:60]!r}")
        ids[source] = value
    return ids


class _RowReader:
    def __init__(self, settings: GenericCsvSettings, scale: Scale) -> None:
        self.settings = settings
        self.scale = scale

    def text(self, value: str, what: str) -> str | None:
        if len(value) > self.settings.max_text_chars:
            raise RowError(f"{what} is longer than {self.settings.max_text_chars} characters")
        return value or None

    def rating(self, text: str, what: str) -> float | None:
        if not text:
            return None
        value = _number(text, what)
        if not self.scale.low <= value <= self.scale.high:
            raise RowError(f"{what} {text!r} is off the {self.scale.label} scale")
        return value

    def row(self, number: int, cell: Mapping[str, str]) -> CsvRow:
        settings = self.settings
        medium_text = cell["medium"].casefold()
        try:
            medium = Medium(medium_text)
        except ValueError:
            raise RowError(
                f"medium {cell['medium'][:20]!r} is not one of {', '.join(m.value for m in Medium)}"
            ) from None
        title = self.text(cell["title"], "title")
        original = self.text(cell["original_title"], "original title")
        if not title and not original:
            raise RowError("no title")
        main = original or title
        assert main is not None
        aka = title if original and title and title != original else None
        year = _whole(cell["year"], "year", 1, 9999) if cell["year"] else None
        length = _number(cell["length"], "length") if cell["length"] else None
        if length is not None and length <= 0:
            raise RowError(f"length {cell['length']!r} is not above 0")
        start = parse_day(cell["start"], cell["start_precision"], "start")
        finish = parse_day(cell["finish"], cell["finish_precision"], "finish")
        quality = self.rating(cell["quality"], "quality")
        enjoyment = self.rating(cell["enjoyment"], "enjoyment")
        status = self.status(
            cell["status"],
            rated=quality is not None or enjoyment is not None,
            finished=finish is not None,
        )
        if status is Status.BACKLOG and (start or finish or quality or enjoyment):
            raise RowError("a backlog row has no dates or ratings (give it a status)")
        if (
            start
            and finish
            and not dates_in_order(start.value, start.precision, finish.value, finish.precision)
        ):
            raise RowError("finish is before start")
        note = cell["note"]
        if len(note) > settings.max_note_chars:
            raise RowError(f"note is longer than {settings.max_note_chars} characters")
        explicit = self.text(cell["key"], "key")
        key = explicit or f"{medium.value}:{normalise_title(main)}:{year or ''}"
        return CsvRow(
            number=number,
            keyed=bool(explicit),
            key=key,
            medium=medium,
            title=main,
            aka=aka,
            polish_title=self.text(cell["polish_title"], "polish title"),
            year=year,
            creator=self.text(cell["creator"], "creator"),
            length=length,
            ids=parse_ids(cell["ids"], settings),
            status=status,
            start=start,
            finish=finish,
            period=self.text(cell["period"], "period"),
            quality=quality,
            enjoyment=enjoyment,
            note=note or None,
            priority=_whole(cell["priority"], "priority", 1, 10) if cell["priority"] else None,
        )

    def status(self, text: str, *, rated: bool, finished: bool) -> Status:
        """The STATUS cell; empty = finished when rated or with a finish date, else backlog."""
        if not text:
            return Status.FINISHED if rated or finished else Status.BACKLOG
        status = self.settings.status(text)
        if status is None:
            raise RowError(
                f"status {text[:30]!r} is not one of {', '.join(s.value for s in Status)}"
            )
        return status


def parse_csv(text: str, scale: Scale, settings: GenericCsvSettings | None = None) -> CsvFile:
    """The valid rows of the CSV text; invalid ones (and repeated keys) are listed apart."""
    settings = settings or load_generic_csv_settings()
    first_line = text.split("\n", 1)[0]
    delimiter = max(DELIMITERS, key=first_line.count)
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    columns = _columns(reader.fieldnames or [], settings)
    parsed = CsvFile([])
    known = set(columns.values())
    extra = [h.strip() for h in reader.fieldnames or [] if h and h not in known]
    if extra:
        parsed.warnings.append(f"columns ignored (not in the template): {', '.join(extra)}")
    rows = _RowReader(settings, scale)
    keys: set[str] = set()
    for index, raw in enumerate(reader):
        number = index + 2
        if index >= settings.max_rows:
            raise GenericCsvError(f"the file has more than {settings.max_rows} rows")
        cell = {
            key: (raw.get(columns[key]) or "").strip() if key in columns else ""
            for key in settings.columns
        }
        if not any(cell.values()):
            continue  # a blank line
        try:
            row = rows.row(number, cell)
        except RowError as error:
            title = cell["original_title"] or cell["title"]
            parsed.invalid.append(InvalidRow(number, title[:80], str(error)))
            continue
        if row.key in keys:
            parsed.invalid.append(
                InvalidRow(number, row.title, f"key {row.key!r} repeats an earlier row")
            )
            continue
        keys.add(row.key)
        parsed.rows.append(row)
    return parsed


def read_csv(path: Path, scale: Scale, settings: GenericCsvSettings | None = None) -> CsvFile:
    """Every row of the CSV at `path`. Raises `GenericCsvError` when it can't be read."""
    settings = settings or load_generic_csv_settings()
    if not path.is_file():
        raise GenericCsvError(f"no file at {path}")
    set_csv_field_limit()
    limits = load_security_settings().files.model_copy(
        update={"max_file_bytes": settings.max_file_bytes}
    )
    try:
        data = read_capped(path, limits)
    except FileLimitError as error:
        raise GenericCsvError(str(error)) from None
    parsed = parse_csv(data.decode("utf-8-sig", errors="replace"), scale, settings)
    if not parsed.rows and not parsed.invalid:
        raise GenericCsvError(f"no rows in {path}")
    return parsed
