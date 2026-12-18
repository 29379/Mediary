"""SIDE DATASET statistics on small synthetic datasets (values worked out by hand)."""

import math
import uuid

import pytest

from mediary.side_datasets.parameters import DatasetParameters, load_defaults
from mediary.side_datasets.stats import (
    ALL,
    GROUP_PREFIX,
    SideDatasetStats,
    SideSummaryStats,
    StatsCategory,
    StatsInput,
    StatsItem,
    StatsSubject,
    UnknownPerspectiveError,
    compute_stats,
    correlation,
    explore,
    moving_averages,
    position,
    progression_positions,
    quartile,
    slope,
)

MAIN, OPTIONAL = GROUP_PREFIX + "Main", GROUP_PREFIX + "Optional"
DICTIONARY = (
    StatsCategory("Boss", "Main", "Base"),
    StatsCategory("Mini", "Optional", "Base"),
    StatsCategory("DLC boss", "Main", "DLC"),
)
PARAMETERS = DatasetParameters(
    min_valid_rating=1,
    small_sample_n=3,
    window_half_width=0.15,
    min_items_per_window=2,
    moving_average_half_window=2,
)

type Rows = list[tuple[str, int]]  # (category, rating) in PLAY ORDER


def _subject(label: str, rows: Rows) -> StatsSubject:
    items = tuple(
        StatsItem(id=uuid.uuid4(), name=f"{label} {i}", category=category, rating=rating)
        for i, (category, rating) in enumerate(rows)
    )
    return StatsSubject(id=uuid.uuid4(), label=label, short_label=label[:2], items=items)


def _input(subjects: dict[str, Rows], parameters: DatasetParameters = PARAMETERS) -> StatsInput:
    return StatsInput(
        subjects=tuple(_subject(label, rows) for label, rows in subjects.items()),
        dictionary=DICTIONARY,
        parameters=parameters,
        rating_min=1,
        rating_max=6,
        settings=load_defaults().stats,
    )


def _table(stats: SideDatasetStats, key: str, index: int = 0) -> SideSummaryStats:
    table = next(t for t in stats.perspectives if t.perspective.key == key)
    return table.rows[index].stats


# --- maths ----------------------------------------------------------------------------------


def test_quartile_is_inclusive() -> None:
    assert (quartile([4, 1, 3, 2], 1), quartile([4, 1, 3, 2], 3)) == (1.75, 3.25)
    assert quartile([1, 2, 4, 6, 6], 1) == 2
    assert quartile([5], 1) == quartile([5], 3) == 5


def test_slope_and_correlation() -> None:
    assert slope([1, 3, 5], [0, 0.5, 1]) == pytest.approx(4)
    assert correlation([1, 3, 5], [0, 0.5, 1]) == pytest.approx(1)
    assert correlation([5, 3, 1], [0, 0.5, 1]) == pytest.approx(-1)
    assert slope([1, 2], [0.5, 0.5]) is None  # x doesn't vary
    assert slope([4, 4, 4], [0, 0.5, 1]) == 0
    assert correlation([4, 4, 4], [0, 0.5, 1]) is None  # y doesn't vary


def test_positions_and_moving_average() -> None:
    assert position(1, 1) == 0.5
    assert [position(k, 3) for k in (1, 2, 3)] == [0, 0.5, 1]
    averages = moving_averages([4, 5, 4, 1, 6], 2)
    assert averages == pytest.approx([13 / 3, 3.5, 4, 4, 11 / 3])
    assert moving_averages([2, 4], 0) == [2, 4]
    assert progression_positions(4) == [0, 0.25, 0.5, 0.75, 1]


# --- statistics table -----------------------------------------------------------------------


def test_summary_statistics_of_one_subject() -> None:
    data = _input(
        {"Game": [("Boss", 0), ("Boss", 2), ("Boss", 4), ("Mini", 6), ("Boss", 6), ("Mini", 1)]}
    )
    s = _table(compute_stats(data), ALL)

    assert (s.n, s.mean, s.median, s.q1, s.q3, s.min, s.max) == (5, 3.8, 4, 2, 6, 1, 6)
    assert s.sd == pytest.approx(math.sqrt(5.2))  # sample SD: Σ(x - 3.8)² = 20.8, ÷ (n - 1)
    assert s.se == pytest.approx(math.sqrt(5.2) / math.sqrt(5))
    assert s.ci_low == pytest.approx(3.8 - 2 * s.se)
    assert s.ci_high == pytest.approx(3.8 + 2 * s.se)
    assert (s.share_top, s.share_bottom) == (0.4, 0.4)  # 5-6 and 1-2
    assert s.distribution == [1, 1, 0, 1, 0, 2]  # ratings 1 … 6; the 0 is not rated
    assert (s.meets_threshold, s.small_sample) == (True, False)

    main, optional = _table(compute_stats(data), MAIN), _table(compute_stats(data), OPTIONAL)
    assert (main.n, main.mean) == (3, 4)
    assert (optional.n, optional.mean, optional.sd) == (2, 3.5, pytest.approx(math.sqrt(12.5)))


def test_empty_and_single_item_subjects() -> None:
    stats = compute_stats(_input({"Empty": [("Boss", 0)], "One": [("Boss", 5)]}))
    empty, one = _table(stats, ALL, 0), _table(stats, ALL, 1)
    assert (empty.n, empty.mean, empty.small_sample, empty.distribution) == (
        0,
        None,
        False,
        [0] * 6,
    )
    assert (one.n, one.mean, one.sd, one.se, one.ci_low) == (1, 5, None, None, None)
    assert (one.small_sample, one.meets_threshold) == (True, False)
    assert [s.has_items for s in stats.subjects] == [True, True]


def test_highest_lowest_and_margin_of_error() -> None:
    stats = compute_stats(
        _input(
            {
                "High": [("Boss", 6), ("Boss", 5), ("Boss", 6)],
                "Close": [("Boss", 5), ("Boss", 6), ("Boss", 4)],
                "Low": [("Boss", 1), ("Boss", 1), ("Boss", 2)],
                "Few": [("Boss", 6)],  # n < 3: ignored by the rankings
            }
        )
    )
    table = next(t for t in stats.perspectives if t.perspective.key == ALL)
    high, close, low, few = (row.stats for row in table.rows)
    assert (table.highest, table.lowest) == (pytest.approx(17 / 3), pytest.approx(4 / 3))
    assert table.highest_se == high.se
    assert (high.near_highest, close.near_highest, low.near_highest) == (True, True, False)
    assert (high.near_lowest, close.near_lowest, low.near_lowest) == (False, False, True)
    assert (few.near_highest, few.meets_threshold) == (False, False)
    # Close: 17/3 - 5 = 0.67 < 2 x √(SE_high² + SE_close²) = 1.33
    assert 2 * math.sqrt(high.se**2 + close.se**2) > 17 / 3 - 5


# --- comparisons and trends -----------------------------------------------------------------


def test_group_and_source_comparisons() -> None:
    rows: Rows = [
        ("Boss", 4), ("Mini", 2), ("Boss", 6), ("Mini", 3),
        ("Boss", 5), ("DLC boss", 6), ("DLC boss", 4),
    ]  # fmt: skip
    stats = compute_stats(_input({"Game": rows}))

    group = stats.group_comparison[0]
    assert (group.n_first, group.n_second) == (5, 2)
    assert (group.mean_first, group.mean_second, group.difference) == (5, 2.5, 2.5)
    main, optional = _table(stats, MAIN), _table(stats, OPTIONAL)
    assert group.margin == pytest.approx(2 * math.sqrt(main.se**2 + optional.se**2))
    assert group.clear is (group.margin < 2.5)
    assert group.small_sample is True  # 2 < 3

    source = stats.source_comparison[0]
    assert (source.n_base, source.n_dlc, source.mean_base, source.mean_dlc) == (5, 2, 4, 5)
    assert source.difference == 1
    # SD base [4, 2, 6, 3, 5] = √2.5, DLC [6, 4] = √2: 2 x √(2.5 / 5 + 2 / 2)
    assert source.margin == pytest.approx(2 * math.sqrt(0.5 + 1))
    assert source.clear is False
    assert stats.groups == ["Main", "Optional"] and stats.sources == ["Base", "DLC"]


def test_comparisons_need_two_groups_and_two_sources() -> None:
    data = _input({"Game": [("Boss", 3)]})
    one_group = StatsInput(
        subjects=data.subjects,
        dictionary=(StatsCategory("Boss", "Main", "Base"),),
        parameters=data.parameters,
        rating_min=1,
        rating_max=6,
        settings=data.settings,
    )
    stats = compute_stats(one_group)
    assert (stats.group_comparison, stats.source_comparison) == ([], [])
    assert [p.perspective.key for p in stats.perspectives] == [MAIN, ALL]


def test_trends_use_whole_group_and_base_positions() -> None:
    rows: Rows = [("Boss", 1), ("Mini", 3), ("Boss", 3), ("Boss", 0), ("Mini", 3), ("DLC boss", 6)]
    trends = compute_stats(_input({"Game": rows})).trends[0]

    # whole game: ratings 1, 3, 3, 3, 6 at 0, ¼, ½, ¾, 1
    assert trends.all.n == 5
    assert trends.all.slope == pytest.approx(slope([1, 3, 3, 3, 6], [0, 0.25, 0.5, 0.75, 1]))
    assert trends.all.slope == pytest.approx(4)
    # without DLC: 1, 3, 3, 3 at 0, ⅓, ⅔, 1
    assert (trends.base.n, trends.base.slope) == (4, pytest.approx(1.8))
    # Main: 1, 3, 6 at 0, ½, 1; Optional has 2 items (< 3): no slope
    assert (trends.groups["Main"].n, trends.groups["Main"].slope) == (3, pytest.approx(5))
    assert trends.groups["Main"].r == pytest.approx(correlation([1, 3, 6], [0, 0.5, 1]))
    assert (trends.groups["Optional"].n, trends.groups["Optional"].slope) == (2, None)
    assert trends.groups["Optional"].r is None


# --- progression, explorer, quality, questions ----------------------------------------------


def test_windowed_progression() -> None:
    rows: Rows = [("Boss", r) for r in (1, 2, 3, 4, 5)]  # positions 0, ¼, ½, ¾, 1
    data = _input({"Game": rows, "Short": [("Boss", 6), ("Boss", 6)]})
    series = next(s for s in compute_stats(data).progression if s.perspective.key == ALL)

    assert series.positions == progression_positions(20)
    game, short = series.lines
    at = {x: i for i, x in enumerate(series.positions)}
    # windows of ± 0.15, bounds included: 0.15 → [0, 0.3], 0.4 → [0.25, 0.55]
    assert game.counts[at[0.15]] == 2 and game.means[at[0.15]] == 1.5
    assert game.counts[at[0.4]] == 2 and game.means[at[0.4]] == 2.5
    assert game.counts[at[0]] == 1 and game.means[at[0]] is None  # 1 item < 2
    assert (short.n, short.enough) == (2, False)
    assert short.means == [None] * 21 and short.counts[at[0]] == 1


def test_progression_per_group_uses_positions_within_the_group() -> None:
    rows: Rows = [("Mini", 1), ("Boss", 2), ("Mini", 1), ("Boss", 4), ("Boss", 6)]
    stats = compute_stats(_input({"Game": rows}))
    main = next(s for s in stats.progression if s.perspective.key == MAIN).lines[0]
    assert (main.n, main.enough) == (3, True)
    assert main.counts[0] == 1 and main.counts[10] == 1 and main.counts[20] == 1  # 0, ½, 1


def test_explorer_moving_average_and_perspective() -> None:
    rows: Rows = [("Boss", 4), ("Mini", 0), ("Mini", 5), ("Boss", 4), ("Boss", 1), ("Mini", 6)]
    data = _input({"Game": rows})
    subject = data.subjects[0]

    every = explore(data, subject.id)
    assert [p.rating for p in every.points] == [4, 5, 4, 1, 6]
    assert [p.number for p in every.points] == [1, 2, 3, 4, 5]
    assert [m.moving_average for m in every.points] == pytest.approx([13 / 3, 3.5, 4, 4, 11 / 3])
    assert every.points[1].name == "Game 2"

    optional = explore(data, subject.id, OPTIONAL)
    assert [p.rating for p in optional.points] == [5, 6]
    assert [p.number_in_subject for p in optional.points] == [2, 5]
    assert [p.moving_average for p in optional.points] == [5.5, 5.5]

    with pytest.raises(UnknownPerspectiveError):
        explore(data, subject.id, "group:Nope")


def test_quality_checks_and_unknown_categories() -> None:
    rows: Rows = [("Boss", 3), ("Chalice", 5), ("Boss", 0), ("Chalice", 0)]
    stats = compute_stats(_input({"Game": rows, "Empty": []}))
    assert stats.quality.model_dump() == {
        "unknown_category_items": 2,
        "unknown_categories": ["Chalice"],
        "unrated_items": 2,
        "rated_items": 2,
        "empty_subjects": 1,
    }
    # an unknown category counts in "all" but in no group
    assert (_table(stats, ALL).n, _table(stats, MAIN).n) == (2, 1)
    assert [s.has_items for s in stats.subjects] == [True, False]


def test_question_table() -> None:
    stats = compute_stats(
        _input(
            {
                "Rising": [("Boss", 1), ("Boss", 3), ("Boss", 5), ("DLC boss", 6)],
                "Flat": [("Boss", 4), ("Boss", 4), ("Boss", 4), ("Mini", 2)],
                "Few": [("Boss", 6), ("Mini", 5), ("Mini", 6)],
            }
        )
    )
    ids = [s.id for s in stats.subjects]
    q = next(q for q in stats.questions.perspectives if q.perspective.key == MAIN)
    # Main: Rising 1, 3, 5, 6 (mean 3.75, SE 1.1), Flat 4, 4, 4, Few 6 (n < 3)
    assert q.highest_mean is not None and q.highest_mean.subject_ids == [ids[1]]
    assert q.highest_mean.value == 4
    assert q.highest_mean.within_margin == [ids[0]]
    assert q.lowest_mean is not None and q.lowest_mean.subject_ids == [ids[0]]
    assert q.lowest_mean.value == 3.75 and q.lowest_mean.within_margin == [ids[1]]
    assert q.most_consistent is not None and q.most_consistent.subject_ids == [ids[1]]
    assert q.most_consistent.value == 0
    assert q.most_variable is not None and q.most_variable.subject_ids == [ids[0]]
    assert q.biggest_increase is not None and q.biggest_increase.subject_ids == [ids[0]]
    assert q.biggest_increase_without_dlc is None  # only on "all"
    assert q.excluded == [ids[2]]  # 1 Main item < 3

    every = next(q for q in stats.questions.perspectives if q.perspective.key == ALL)
    assert every.biggest_increase_without_dlc is not None
    assert every.biggest_increase_without_dlc.subject_ids == [ids[0]]
    assert every.excluded == []

    summary = stats.questions
    # Rising has no Optional item; Flat and Few have a group with n = 1 (no SE, no margin)
    assert summary.first_group_higher.model_dump() == {
        "compared": 2, "higher": 2, "clearly_higher": 0,
    }  # fmt: skip
    assert (summary.dlc_higher.compared, summary.dlc_higher.higher) == (1, 1)
    assert (summary.rising.compared, summary.rising.higher) == (3, 1)  # Flat falls, Few is 0
    assert (summary.rising_without_dlc.compared, summary.rising_without_dlc.higher) == (3, 1)


def test_ties_are_all_named() -> None:
    stats = compute_stats(_input({"A": [("Boss", 3)] * 3, "B": [("Boss", 3)] * 3}))
    q = next(q for q in stats.questions.perspectives if q.perspective.key == ALL)
    assert q.highest_mean is not None
    assert q.highest_mean.subject_ids == [s.id for s in stats.subjects]
    assert q.highest_mean.within_margin == []
