from datetime import date

import pytest

from mediary.library.enums import DatePrecision
from mediary.metadata.dates import UNKNOWN, earliest, parse_english, parse_iso, parse_wikidata

DAY, MONTH, YEAR = DatePrecision.DAY, DatePrecision.MONTH, DatePrecision.YEAR


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("18 Jun, 2020", (date(2020, 6, 18), DAY)),
        ("Jun 18, 2020", (date(2020, 6, 18), DAY)),
        ("18 June, 2020", (date(2020, 6, 18), DAY)),
        ("March 2025", (date(2025, 3, 1), MONTH)),
        ("Mar 2025", (date(2025, 3, 1), MONTH)),
        ("Q2 2025", (date(2025, 1, 1), YEAR)),
        ("2026", (date(2026, 1, 1), YEAR)),
        ("Coming soon", UNKNOWN),
        ("To be announced", UNKNOWN),
        ("", UNKNOWN),
        (None, UNKNOWN),
    ],
)
def test_parse_english(text: str | None, expected: object) -> None:
    assert parse_english(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2019-05-28", (date(2019, 5, 28), DAY)),
        ("2019-05", (date(2019, 5, 1), MONTH)),
        ("2019", (date(2019, 1, 1), YEAR)),
        ("2019-02-30", UNKNOWN),
        ("soon", UNKNOWN),
        (None, UNKNOWN),
    ],
)
def test_parse_iso(text: str | None, expected: object) -> None:
    assert parse_iso(text) == expected


@pytest.mark.parametrize(
    ("value", "precision", "expected"),
    [
        ("2019-05-28T00:00:00Z", 11, (date(2019, 5, 28), DAY)),
        ("2019-05-28T00:00:00Z", 10, (date(2019, 5, 1), MONTH)),
        ("2019-05-28T00:00:00Z", 9, (date(2019, 1, 1), YEAR)),
        ("+2019-00-00T00:00:00Z", 9, (date(2019, 1, 1), YEAR)),
        ("2010-01-01T00:00:00Z", 8, UNKNOWN),  # decade: too vague to store
    ],
)
def test_parse_wikidata(value: str, precision: int, expected: object) -> None:
    assert parse_wikidata(value, precision) == expected


def test_earliest_ignores_unknown_dates() -> None:
    dates = [UNKNOWN, (date(2022, 9, 15), DAY), (date(2019, 5, 28), DAY)]
    assert earliest(dates) == (date(2019, 5, 28), DAY)
    assert earliest([UNKNOWN]) == UNKNOWN
