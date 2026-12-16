"""Release-date parsing shared by the SOURCE clients. Dates are (value, precision) pairs;
`year` dates are stored as 1 Jan and `month` dates as day 1 (see DatePrecision)."""

import re
from datetime import date, datetime

from mediary.library.enums import DatePrecision

type PartialDate = tuple[date | None, DatePrecision]

UNKNOWN: PartialDate = (None, DatePrecision.UNKNOWN)

_DAY_FORMATS = ("%d %b, %Y", "%b %d, %Y", "%d %B, %Y", "%B %d, %Y", "%d %b %Y", "%b %d %Y")
_MONTH_FORMATS = ("%b %Y", "%B %Y", "%b, %Y", "%B, %Y")
_YEAR = re.compile(r"\b(\d{4})\b")
_WIKIDATA_TIME = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
# Wikidata time precision: 9 = year, 10 = month, 11 = day (finer values count as day).
_WIKIDATA_PRECISION = {9: DatePrecision.YEAR, 10: DatePrecision.MONTH}


def truncate(value: date, precision: DatePrecision) -> date:
    if precision is DatePrecision.YEAR:
        return value.replace(month=1, day=1)
    if precision is DatePrecision.MONTH:
        return value.replace(day=1)
    return value


def parse_iso(text: str | None) -> PartialDate:
    """`2015-05-18`, `2015-05` or `2015` (RAWG and similar)."""
    if not text:
        return UNKNOWN
    parts = text.strip()[:10].split("-")
    try:
        numbers = [int(part) for part in parts]
        if len(numbers) >= 3:
            return date(numbers[0], numbers[1], numbers[2]), DatePrecision.DAY
        if len(numbers) == 2:
            return date(numbers[0], numbers[1], 1), DatePrecision.MONTH
        return date(numbers[0], 1, 1), DatePrecision.YEAR
    except ValueError:
        return UNKNOWN


def parse_english(text: str | None) -> PartialDate:
    """Store-page dates: `18 Jun, 2020`, `Jun 18, 2020`, `June 2025`, `Q2 2025`, `2025`.
    Anything without a year (`Coming soon`, `To be announced`) is unknown."""
    if not text:
        return UNKNOWN
    cleaned = text.strip()
    for formats, precision in (
        (_DAY_FORMATS, DatePrecision.DAY),
        (_MONTH_FORMATS, DatePrecision.MONTH),
    ):
        for fmt in formats:
            try:
                return datetime.strptime(cleaned, fmt).date(), precision
            except ValueError:
                continue
    year = _YEAR.search(cleaned)
    if year is None:
        return UNKNOWN
    return date(int(year.group(1)), 1, 1), DatePrecision.YEAR


def parse_wikidata(value: str, precision: int) -> PartialDate:
    """A WDQS time value (`2019-05-28T00:00:00Z`) with its time precision."""
    match = _WIKIDATA_TIME.match(value.lstrip("+"))
    if precision < 9 or match is None:
        return UNKNOWN
    year, month, day = (int(part) for part in match.groups())
    level = _WIKIDATA_PRECISION.get(precision, DatePrecision.DAY)
    try:
        return truncate(date(year, max(month, 1), max(day, 1)), level), level
    except ValueError:
        return UNKNOWN


def earliest(dates: list[PartialDate]) -> PartialDate:
    known = [item for item in dates if item[0] is not None]
    return min(known, key=lambda item: item[0] or date.max) if known else UNKNOWN
