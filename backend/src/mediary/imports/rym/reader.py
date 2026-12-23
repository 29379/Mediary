"""Reading RateYourMusic's `/musicexport` CSV (pure, no database). Columns are found by header
names from `defaults/rym.toml`, and the rating scale is a setting there (or detected)."""

import csv
import html
import io
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, PositiveInt

from mediary.security.files import FileLimitError, read_capped, set_csv_field_limit
from mediary.security.ids import is_valid_id

ID_SOURCE = "rym"  # the `[external_ids]` pattern the row key must match (security.toml)


class RymError(Exception):
    """The CSV can't be read (no file, or a required column is missing)."""


class Ownership(StrEnum):
    OWNED = "owned"
    WANTED = "wanted"


class MediaType(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    platform: str
    format: Literal["physical", "digital"]


class RymSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str
    scale: Literal["1-10", "0.5-5", "auto"]
    zero_unrated: bool
    required: tuple[str, ...]
    max_text_chars: PositiveInt  # title, artist, media type
    max_review_chars: PositiveInt
    columns: dict[str, tuple[str, ...]]
    ownership: dict[str, tuple[str, ...]]
    media_types: dict[str, MediaType]

    def media_type(self, name: str) -> MediaType | None:
        """The PLATFORM a Media Type means (case ignored)."""
        folded = name.casefold()
        return next((m for key, m in self.media_types.items() if key.casefold() == folded), None)


@cache
def load_rym_settings() -> RymSettings:
    path = resources.files("mediary.imports.rym").joinpath("defaults/rym.toml")
    return RymSettings.model_validate(tomllib.loads(path.read_text("utf-8")))


@dataclass(frozen=True)
class Scale:
    """The rating scale the file's ratings are read on, and whether it was detected."""

    low: float
    high: float
    detected: bool

    @property
    def label(self) -> str:
        how = "detected from the ratings" if self.detected else "set in rym.toml"
        return f"{self.low:g}-{self.high:g} ({how})"


SCALE_1_10 = (1.0, 10.0)
SCALE_STARS = (0.5, 5.0)


def detect_scale(ratings: Sequence[float]) -> tuple[float, float]:
    """1-10 when a rating is above 5 or isn't a half step; otherwise half stars (0.5-5)."""
    if any(value > 5 or (value * 2) % 1 for value in ratings):
        return SCALE_1_10
    return SCALE_STARS


@dataclass(frozen=True)
class RymRow:
    """One album of the export."""

    key: str  # the RYM album id
    title: str
    artist: str | None
    year: int | None
    rating: float | None  # on the file's scale; None = not rated
    ownership: Ownership | None
    media_type: str | None
    review: str | None


@dataclass
class RymFile:
    rows: list[RymRow]
    scale: Scale
    warnings: list[str] = field(default_factory=list)


def _columns(headers: Sequence[str], settings: RymSettings) -> dict[str, str]:
    """Column key → the header it is in this file (the first listed name present)."""
    by_name = {header.strip().casefold(): header for header in headers}
    found: dict[str, str] = {}
    for key, names in settings.columns.items():
        header = next(
            (by_name[n.strip().casefold()] for n in names if n.strip().casefold() in by_name),
            None,
        )
        if header is not None:
            found[key] = header
    missing = [key for key in settings.required if key not in found]
    if missing:
        expected = "; ".join(
            f"{key}: {' / '.join(settings.columns.get(key, ()))}" for key in missing
        )
        raise RymError(
            f"no column for {expected} (found: {', '.join(h.strip() for h in headers) or 'none'})"
            "; add the header to rym.toml if RYM renamed it"
        )
    return found


def _number(text: str) -> float | None:
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return None


def _year(text: str) -> int | None:
    digits = text.strip()[:4]
    return int(digits) if len(digits) == 4 and digits.isdigit() else None


def _name(first: str, last: str) -> str:
    """ "The" + "1975" → "The 1975"; a band has only the last name."""
    return " ".join(part for part in (first, last) if part)


def _ownership(value: str, settings: RymSettings) -> Ownership | None:
    folded = value.casefold()
    for meaning, codes in settings.ownership.items():
        if folded in (code.casefold() for code in codes):
            return Ownership(meaning) if meaning in Ownership else None
    return None


def parse_csv(text: str, settings: RymSettings | None = None) -> RymFile:
    """The albums in the CSV text, each RYM id once (the first row)."""
    settings = settings or load_rym_settings()
    reader = csv.DictReader(io.StringIO(text))
    columns = _columns(reader.fieldnames or [], settings)
    warnings: list[str] = []
    rows: dict[str, RymRow] = {}
    unknown: set[str] = set()
    for raw in reader:

        def value(key: str, raw: Mapping[str, str | None] = raw) -> str:
            header = columns.get(key)
            return html.unescape((raw.get(header) or "").strip()) if header else ""

        key = value("id")
        title = value("title")
        if not key or not title or key in rows:
            continue
        if not is_valid_id(ID_SOURCE, key):
            warnings.append(f"skipped a row with a malformed RYM album id: {key[:40]!r}")
            continue
        artist = _name(value("first_name"), value("last_name")) or _name(
            value("first_name_localized"), value("last_name_localized")
        )
        media_type = value("media_type")
        if max(len(title), len(artist), len(media_type)) > settings.max_text_chars:
            warnings.append(f"skipped RYM album {key}: a text over {settings.max_text_chars} chars")
            continue
        review = value("review")
        if len(review) > settings.max_review_chars:
            warnings.append(f"{title!r}: review cut to {settings.max_review_chars} chars")
            review = review[: settings.max_review_chars]
        rating = _number(value("rating"))
        owned = value("ownership")
        ownership = _ownership(owned, settings)
        if ownership is None and owned and owned.casefold() not in _known_codes(settings):
            unknown.add(owned)
        rows[key] = RymRow(
            key=key,
            title=title,
            artist=artist or None,
            year=_year(value("year")),
            rating=None if rating is None or (rating == 0 and settings.zero_unrated) else rating,
            ownership=ownership,
            media_type=media_type or None,
            review=review or None,
        )
    if unknown:
        warnings.append(
            f"unknown Ownership values (nothing done with them; add them to rym.toml): "
            f"{', '.join(sorted(unknown))}"
        )
    return RymFile(list(rows.values()), _scale(rows.values(), settings), warnings)


def _known_codes(settings: RymSettings) -> set[str]:
    return {code.casefold() for codes in settings.ownership.values() for code in codes}


def _scale(rows: Iterable[RymRow], settings: RymSettings) -> Scale:
    if settings.scale == "1-10":
        return Scale(*SCALE_1_10, detected=False)
    if settings.scale == "0.5-5":
        return Scale(*SCALE_STARS, detected=False)
    ratings = [row.rating for row in rows if row.rating is not None]
    return Scale(*detect_scale(ratings), detected=True)


def read_csv(path: Path) -> RymFile:
    """Every album in the CSV at `path`. Raises `RymError` when it can't be read."""
    if not path.is_file():
        raise RymError(f"no file at {path}")
    set_csv_field_limit()
    try:
        data = read_capped(path)
    except FileLimitError as error:
        raise RymError(str(error)) from None
    parsed = parse_csv(data.decode("utf-8-sig", errors="replace"))
    if not parsed.rows:
        raise RymError(f"no albums in {path}")
    return parsed
