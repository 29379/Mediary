import pytest

from mediary.library.enums import Medium
from mediary.library.media import load_media_settings
from mediary.sorting.score import (
    ScoreWeights,
    episodes_length,
    estimated_hours,
    length_from_hours,
    median_hours,
    priority_score,
)

SHEET = ScoreWeights(length=0.05, priority=1.5, owned=0.0)


def _score(hours: float | None, priority: int | None, **kwargs: object) -> float:
    options: dict[str, object] = {
        "owned": False,
        "weights": SHEET,
        "median": None,
        "unknown_priority": 10,
    }
    options.update(kwargs)
    return priority_score(hours, priority, **options).total  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("hours", "priority", "total"),
    [(8, 1, 1.9), (15, 4, 6.75)],  # the sheet's Total Points: Silent Hill, Luigi's Mansion 3
)
def test_reproduces_the_sheet_total_points(hours: float, priority: int, total: float) -> None:
    assert _score(hours, priority) == pytest.approx(total)


def test_breakdown_terms() -> None:
    breakdown = priority_score(
        15,
        4,
        owned=True,
        weights=ScoreWeights(length=0.05, priority=1.5, owned=2),
        median=None,
        unknown_priority=10,
    )
    assert breakdown.length_term == pytest.approx(0.75)
    assert breakdown.priority_term == pytest.approx(6)
    assert breakdown.owned_term == 2
    assert breakdown.total == pytest.approx(4.75)
    assert not breakdown.length_estimated
    assert not breakdown.priority_estimated


def test_owned_term_is_zero_when_not_owned() -> None:
    weights = ScoreWeights(length=0, priority=1, owned=3)
    assert _score(10, 2, weights=weights, owned=False) == 2
    assert _score(10, 2, weights=weights, owned=True) == -1


def test_unknown_length_uses_the_median_and_is_flagged() -> None:
    breakdown = priority_score(None, 2, owned=False, weights=SHEET, median=20, unknown_priority=10)
    assert breakdown.est_hours == 20
    assert breakdown.length_estimated
    assert breakdown.total == pytest.approx(4)


def test_unknown_length_without_any_median_counts_as_zero() -> None:
    breakdown = priority_score(
        None, 2, owned=False, weights=SHEET, median=None, unknown_priority=10
    )
    assert breakdown.est_hours == 0
    assert breakdown.length_estimated


def test_unknown_priority_uses_the_configured_value() -> None:
    breakdown = priority_score(
        10, None, owned=False, weights=SHEET, median=None, unknown_priority=7
    )
    assert breakdown.priority == 7
    assert breakdown.priority_estimated
    assert breakdown.total == pytest.approx(0.5 + 10.5)


def test_estimated_hours_per_medium() -> None:
    media = load_media_settings()
    assert estimated_hours(12, media[Medium.GAME]) == 12
    assert estimated_hours(400, media[Medium.BOOK]) == 10  # 40 pages / h
    assert estimated_hours(150, media[Medium.FILM]) == 2.5
    assert estimated_hours(episodes_length(10, 45), media[Medium.TV]) == 7.5
    assert estimated_hours(None, media[Medium.ALBUM]) is None


def test_median_ignores_unknown_lengths() -> None:
    assert median_hours([4, None, 10, 6]) == 6
    assert median_hours([None]) is None


def test_length_from_hours_is_the_inverse() -> None:
    media = load_media_settings()
    assert length_from_hours(17.1, media[Medium.GAME]) == 17.1
    assert length_from_hours(116 / 60, media[Medium.FILM]) == 116
    assert length_from_hours(10, media[Medium.BOOK]) == 400
    assert estimated_hours(length_from_hours(2.5, media[Medium.FILM]), media[Medium.FILM]) == 2.5
