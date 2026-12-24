"""Reading the `filmweb-export` CSV (pure, no database). Columns are found by header names
from `defaults/filmweb.toml`, so a renamed header is a one-line data change. Its type column
(`title_type`) sorts each row into films or TV shows; a file without one is all films."""

import csv
import io
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cache
from importlib import resources
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from mediary.library.enums import Medium
from mediary.security.files import FileLimitError, read_capped, set_csv_field_limit


class FilmwebError(Exception):
    """The CSV can't be read (no file, or a required column is missing)."""


class FilmwebSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str
    scale_min: float
    scale_max: float
    zero_unrated: bool
    favourite_values: tuple[str, ...]
    delimiters: str
    tv_types: tuple[str, ...]
    columns: dict[str, tuple[str, ...]]
    required: tuple[str, ...]


@cache
def load_filmweb_settings() -> FilmwebSettings:
    path = resources.files("mediary.imports.filmweb").joinpath("defaults/filmweb.toml")
    return FilmwebSettings.model_validate(tomllib.loads(path.read_text("utf-8")))


@dataclass(frozen=True)
class FilmwebRow:
    """One film or TV show the user rated on Filmweb."""

    key: str  # the Filmweb id
    title: str  # the original title, else the Polish one
    polish_title: str | None
    year: int | None
    rating: float | None  # 1-10; None = not rated
    rated_on: date | None
    favourite: bool
    medium: Medium = Medium.FILM


def _columns(headers: Sequence[str], settings: FilmwebSettings) -> dict[str, str]:
    """Column key → the header it is in this file (the first listed name present)."""
    by_name = {header.strip().casefold(): header for header in headers}
    found: dict[str, str] = {}
    for key, names in settings.columns.items():
        header = next((by_name[n.casefold()] for n in names if n.casefold() in by_name), None)
        if header is not None:
            found[key] = header
    missing = [key for key in settings.required if key not in found]
    if "polish_title" not in found and "original_title" not in found:
        missing.append("polish_title or original_title")
    if missing:
        expected = "; ".join(
            f"{key}: {' / '.join(settings.columns.get(key, ()))}"
            if key in settings.columns
            else key
            for key in missing
        )
        raise FilmwebError(
            f"no column for {expected} (found: {', '.join(headers) or 'none'}); add the "
            "header to filmweb.toml if filmweb-export renamed it"
        )
    return found


def parse_date(text: str) -> date | None:
    """ISO date or date-time, `dd.mm.yyyy`, or a Unix timestamp (seconds or milliseconds)."""
    text = text.strip()
    if not text:
        return None
    if text.isdigit():
        seconds = int(text) / (1000 if len(text) > 11 else 1)
        return datetime.fromtimestamp(seconds, UTC).date()
    for pattern in ("%d.%m.%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:10], pattern).date()
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _number(text: str) -> float | None:
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return None


def parse_csv(text: str, settings: FilmwebSettings | None = None) -> list[FilmwebRow]:
    """The films and TV shows in the CSV text, each Filmweb id once (the first row)."""
    settings = settings or load_filmweb_settings()
    first_line = text.split("\n", 1)[0]
    delimiter = max(settings.delimiters, key=first_line.count)
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    columns = _columns(reader.fieldnames or [], settings)
    favourites = {value.casefold() for value in settings.favourite_values}
    tv_types = {value.casefold() for value in settings.tv_types}
    rows: dict[str, FilmwebRow] = {}
    for raw in reader:

        def value(key: str, raw: Mapping[str, str | None] = raw) -> str:
            header = columns.get(key)
            return (raw.get(header) or "").strip() if header else ""

        key = value("id")
        polish = value("polish_title") or None
        original = value("original_title") or None
        title = original or polish
        if not key or not title or key in rows:
            continue
        year = _number(value("year"))
        rating = _number(value("rating"))
        rows[key] = FilmwebRow(
            key=key,
            title=title,
            polish_title=polish if polish and polish != title else None,
            year=int(year) if year else None,
            rating=None if rating is None or (rating == 0 and settings.zero_unrated) else rating,
            rated_on=parse_date(value("date")),
            favourite=value("favourite").casefold() in favourites,
            medium=Medium.TV if value("type").casefold() in tv_types else Medium.FILM,
        )
    return list(rows.values())


def read_csv(path: Path) -> list[FilmwebRow]:
    """Every film and TV show in the CSV at `path`. Raises `FilmwebError` when it can't be
    read."""
    if not path.is_file():
        raise FilmwebError(f"no file at {path}")
    set_csv_field_limit()
    try:
        data = read_capped(path)
    except FileLimitError as error:
        raise FilmwebError(str(error)) from None
    rows = parse_csv(data.decode("utf-8-sig", errors="replace"))
    if not rows:
        raise FilmwebError(f"no films or TV shows in {path}")
    return rows
