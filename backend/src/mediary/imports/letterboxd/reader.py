"""Reading the Letterboxd export (pure, no database): the ZIP's CSVs → one `LetterboxdFilm`
per film, with its diary watches and reviews.

Films carry no shared ID, only Letterboxd URIs, and a diary / review row's URI may be its own
log entry rather than the film's. So rows are grouped into films by normalised Name + Year,
and a review joins its diary row by URI, else by the same film and Watched Date.
"""

import csv
import io
import tomllib
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import cache
from importlib import resources
from pathlib import Path, PurePosixPath

from pydantic import BaseModel, ConfigDict

from mediary.imports.matching import normalise_title
from mediary.security.files import FileLimitError, open_zip, read_capped, set_csv_field_limit
from mediary.security.paths import walk_files

FILES = ("watched", "ratings", "diary", "reviews", "watchlist")


class LetterboxdError(Exception):
    """The export can't be read (not a Letterboxd export, or a header is missing)."""


class LetterboxdSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str
    scale_min: float
    scale_max: float
    rewatch_values: tuple[str, ...]
    date_format: str
    files: dict[str, str]
    columns: dict[str, str]
    required: dict[str, tuple[str, ...]]


@cache
def load_letterboxd_settings() -> LetterboxdSettings:
    path = resources.files("mediary.imports.letterboxd").joinpath("defaults/letterboxd.toml")
    return LetterboxdSettings.model_validate(tomllib.loads(path.read_text("utf-8")))


@dataclass(frozen=True)
class DiaryWatch:
    """One diary row: a watch on a day (a rewatch or not), its rating and review then."""

    key: str  # the row's Letterboxd URI
    watched_on: date | None
    rating: float | None
    rewatch: bool
    review: str | None = None


@dataclass
class LetterboxdFilm:
    """Everything the export says about one film."""

    key: str  # the film's Letterboxd URI, else "<normalised name>|<year>"
    title: str
    year: int | None
    watched: bool = False
    watchlist: bool = False
    rating: float | None = None  # ratings.csv: the current rating
    rated_on: date | None = None
    diary: list[DiaryWatch] = field(default_factory=list)
    review: str | None = None  # a review with no diary row to join


# --- the files -----------------------------------------------------------------------------


def export_texts(path: Path, settings: LetterboxdSettings | None = None) -> dict[str, str]:
    """The known CSVs of the export (a ZIP, or its unpacked folder) by kind. Each comes from
    the shallowest place it is found, so `deleted/diary.csv` never stands in for `diary.csv`."""
    settings = settings or load_letterboxd_settings()
    set_csv_field_limit()
    try:
        if path.is_dir():
            # A bounded walk: a folder like C:\ must not be searched to the bottom.
            names = {p.relative_to(path).as_posix(): p for p in walk_files(path, "*.csv")}
            found = _shallowest(names, settings)
            return {
                kind: read_capped(names[name]).decode("utf-8-sig", errors="replace")
                for kind, name in found.items()
            }
        if not zipfile.is_zipfile(path):
            raise LetterboxdError(f"{path} is not a ZIP file (the Letterboxd export)")
        with open_zip(path) as archive:
            members = {name: name for name in archive.namelist() if name.endswith(".csv")}
            found = _shallowest(members, settings)
            return {
                kind: archive.read(name).decode("utf-8-sig", errors="replace")
                for kind, name in found.items()
            }
    except FileLimitError as error:
        raise LetterboxdError(f"the export is too large to import: {error}") from None


def _shallowest(names: Mapping[str, object], settings: LetterboxdSettings) -> dict[str, str]:
    found: dict[str, str] = {}
    for kind in FILES:
        wanted = settings.files[kind].casefold()
        matches = [n for n in names if PurePosixPath(n).name.casefold() == wanted]
        if matches:
            found[kind] = min(matches, key=lambda n: (len(PurePosixPath(n).parts), n))
    if not found:
        listed = ", ".join(settings.files[kind] for kind in FILES)
        raise LetterboxdError(f"no Letterboxd files ({listed}) in the export")
    # Everything under a folder deeper than the shallowest file belongs to a sub-list.
    depth = min(len(PurePosixPath(n).parts) for n in found.values())
    return {k: n for k, n in found.items() if len(PurePosixPath(n).parts) == depth}


def _rows(kind: str, text: str, settings: LetterboxdSettings) -> list[dict[str, str]]:
    """The file's rows by column key; a missing required header is a clear error."""
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip() for h in reader.fieldnames or []]
    missing = [
        settings.columns[key]
        for key in settings.required.get(kind, ())
        if settings.columns[key] not in headers
    ]
    if missing:
        raise LetterboxdError(
            f"{settings.files[kind]}: no column {', '.join(map(repr, missing))} "
            f"(found: {', '.join(headers) or 'none'}); update letterboxd.toml if Letterboxd "
            "renamed it"
        )
    rows = []
    for raw in reader:
        clean = {(k or "").strip(): (v or "").strip() for k, v in raw.items()}
        rows.append({key: clean.get(header, "") for key, header in settings.columns.items()})
    return rows


# --- values --------------------------------------------------------------------------------


def _year(text: str) -> int | None:
    return int(text) if text.isdigit() else None


def _rating(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return value if value > 0 else None


def _date(text: str, settings: LetterboxdSettings) -> date | None:
    try:
        return datetime.strptime(text, settings.date_format).date() if text else None
    except ValueError:
        return None


# --- films ---------------------------------------------------------------------------------


def parse_export(
    texts: Mapping[str, str], settings: LetterboxdSettings | None = None
) -> list[LetterboxdFilm]:
    """The films in the export's CSVs (`kind → text`), in the order first seen."""
    settings = settings or load_letterboxd_settings()
    films: dict[str, LetterboxdFilm] = {}

    def film(row: Mapping[str, str], film_uri: bool) -> LetterboxdFilm | None:
        name = row["name"]
        if not name:
            return None
        year = _year(row["year"])
        group = f"{normalise_title(name)}|{year or ''}"
        found = films.get(group)
        if found is None:
            found = films[group] = LetterboxdFilm(key=group, title=name, year=year)
        if film_uri and row["uri"] and "|" in found.key:
            found.key = row["uri"]  # the film's own URI is its key once known
        return found

    rows = {kind: _rows(kind, texts[kind], settings) for kind in FILES if kind in texts}
    for row in rows.get("watched", []):
        if (found := film(row, film_uri=True)) is not None:
            found.watched = True
    for row in rows.get("ratings", []):
        if (found := film(row, film_uri=True)) is not None:
            found.rating = _rating(row["rating"])
            found.rated_on = _date(row["date"], settings)
            found.watched = True
    for row in rows.get("watchlist", []):
        if (found := film(row, film_uri=True)) is not None:
            found.watchlist = True
    for row in rows.get("diary", []):
        if (found := film(row, film_uri=False)) is not None and row["uri"]:
            found.diary.append(
                DiaryWatch(
                    key=row["uri"],
                    watched_on=_date(row["watched_date"], settings),
                    rating=_rating(row["rating"]),
                    rewatch=row["rewatch"] in settings.rewatch_values,
                )
            )
            found.watched = True
    for row in rows.get("reviews", []):
        if (found := film(row, film_uri=False)) is not None and row["review"]:
            _join_review(found, row["uri"], _date(row["watched_date"], settings), row["review"])
            found.watched = True
    for found in films.values():
        found.diary.sort(key=lambda w: (w.watched_on or date.max, w.key))
    return list(films.values())


def _join_review(film: LetterboxdFilm, uri: str, day: date | None, text: str) -> None:
    for index, watch in enumerate(film.diary):
        if watch.key == uri or (day is not None and watch.watched_on == day):
            film.diary[index] = DiaryWatch(
                watch.key, watch.watched_on, watch.rating, watch.rewatch, text
            )
            return
    film.review = text


def read_export(path: Path) -> list[LetterboxdFilm]:
    """Every film in the export at `path`. Raises `LetterboxdError` when it can't be read."""
    if not path.exists():
        raise LetterboxdError(f"no file or folder at {path}")
    films = parse_export(export_texts(path))
    if not films:
        raise LetterboxdError(f"no films in the Letterboxd export at {path}")
    return films


def film_keys(film: LetterboxdFilm) -> Sequence[str]:
    """Every IMPORT LINK key a film's rows may have."""
    return [f"film:{film.key}", f"watchlist:{film.key}", *(f"diary:{w.key}" for w in film.diary)]
