import uuid
from dataclasses import replace
from datetime import date, datetime

import pytest

from mediary.library.enums import DatePrecision, Medium, Status
from mediary.sorting.policy import (
    Group,
    GroupRule,
    SortField,
    SortItem,
    SortKey,
    SortPolicyConfig,
    is_unreleased,
    sort_items,
)
from mediary.sorting.score import ScoreWeights
from mediary.sorting.settings import load_sort_defaults

TODAY = date(2026, 12, 16)


def _item(title: str, **changes: object) -> SortItem:
    item = SortItem(
        entry_id=uuid.uuid4(),
        medium=Medium.GAME,
        title=title,
        release_date=date(2020, 1, 1),
        release_precision=DatePrecision.YEAR,
        length=10,
        priority=5,
        owned=False,
        status=Status.BACKLOG,
        quality=None,
        enjoyment=None,
        finish_date=None,
        added=datetime(2026, 1, 1),
    )
    return replace(item, **changes)  # type: ignore[arg-type]


def _seeded(name: str) -> SortPolicyConfig:
    return next(p for p in load_sort_defaults().policy if p.name == name).config()


def _spreadsheet_order() -> SortPolicyConfig:
    return _seeded("Spreadsheet order")


def _sort(items: list[SortItem], policy: SortPolicyConfig | None = None) -> list[Group]:
    return sort_items(items, policy or _spreadsheet_order(), today=TODAY, unknown_priority=10)


def _titles(groups: list[Group]) -> dict[str, list[str]]:
    return {group.key: [entry.item.title for entry in group.items] for group in groups}


def _policy(*keys: SortKey) -> SortPolicyConfig:
    return SortPolicyConfig(
        groups=(GroupRule(key="all", label="All"),),
        sort=keys,
        weights=ScoreWeights(length=0.05, priority=1.5, owned=0),
    )


def test_spreadsheet_order_groups() -> None:
    items = [
        _item("Backlog game"),
        _item("Future game", release_date=date(2027, 1, 1)),
        _item("Paused game", status=Status.PAUSED),
        _item("Playing game", status=Status.IN_PROGRESS),
        _item("Dropped game", status=Status.DROPPED),
        _item("Finished game", status=Status.FINISHED),
        _item("Favourite game", status=Status.FINISHED, period_favourite=True),
        _item("Best game", status=Status.FINISHED, all_time=True, period_favourite=True),
    ]
    groups = _sort(items)
    assert [group.key for group in groups] == [
        "all_time",
        "period_favourites",
        "finished",
        "dropped",
        "in_progress",
        "paused",
        "backlog",
        "unreleased",
    ]
    assert _titles(groups)["all_time"] == ["Best game"]  # first matching rule wins
    assert _titles(groups)["unreleased"] == ["Future game"]


def test_library_order_groups() -> None:
    """S9.1: In progress first; 🏆 / ❤️ entries stay in their status group."""
    items = [
        _item("Backlog game"),
        _item("Future game", release_date=date(2027, 1, 1)),
        _item("Paused game", status=Status.PAUSED),
        _item("Playing game", status=Status.IN_PROGRESS),
        _item("Dropped game", status=Status.DROPPED),
        _item("Best game", status=Status.FINISHED, all_time=True, period_favourite=True),
    ]
    groups = sort_items(items, _seeded("Library order"), today=TODAY, unknown_priority=10)
    assert [group.key for group in groups] == [
        "in_progress",
        "paused",
        "backlog",
        "unreleased",
        "finished",
        "dropped",
    ]
    assert _titles(groups)["finished"] == ["Best game"]


def test_backlog_sorts_by_score_ascending() -> None:
    items = [
        _item("Luigi's Mansion 3", length=15, priority=4),  # 6.75
        _item("Silent Hill", length=8, priority=1),  # 1.9
        _item("Long one", length=100, priority=1),  # 6.5
    ]
    groups = _sort(items)
    assert _titles(groups)["backlog"] == ["Silent Hill", "Long one", "Luigi's Mansion 3"]
    totals = [entry.breakdown.total for entry in groups[0].items]
    assert totals == pytest.approx([1.9, 6.5, 6.75])


def test_empty_groups_are_left_out_and_unmatched_go_to_other() -> None:
    policy = SortPolicyConfig(
        groups=(GroupRule(key="done", label="Done", status=(Status.FINISHED,)),),
        sort=(SortKey(key=SortField.SCORE),),
        weights=ScoreWeights(length=0.05, priority=1.5, owned=0),
    )
    groups = _sort([_item("A"), _item("B", status=Status.PAUSED)], policy)
    assert [(group.key, group.label) for group in groups] == [("other", "Other")]
    assert len(groups[0].items) == 2


def test_ties_break_by_title_then_year() -> None:
    items = [
        _item("beta", release_date=date(2021, 1, 1)),
        _item("Alpha", release_date=date(2022, 1, 1)),
        _item("alpha", release_date=date(2019, 1, 1)),
    ]
    groups = _sort(items)
    ordered = [(e.item.title, e.item.release_date) for e in groups[0].items]
    assert ordered == [
        ("alpha", date(2019, 1, 1)),
        ("Alpha", date(2022, 1, 1)),
        ("beta", date(2021, 1, 1)),
    ]


def test_pins_lead_their_group_in_pin_order() -> None:
    items = [
        _item("Cheap", length=1, priority=1),
        _item("Pinned second", length=90, priority=9, pin_position=2),
        _item("Pinned first", length=50, priority=8, pin_position=1),
        _item("Finished pinned", status=Status.FINISHED, pin_position=0),
    ]
    titles = _titles(_sort(items))
    assert titles["backlog"] == ["Pinned first", "Pinned second", "Cheap"]
    assert titles["finished"] == ["Finished pinned"]  # a pin never moves an item across groups


def test_pinned_group_rule() -> None:
    policy = SortPolicyConfig(
        groups=(
            GroupRule(key="pinned", label="Pinned", pinned=True),
            GroupRule(key="rest", label="Rest"),
        ),
        sort=(SortKey(key=SortField.TITLE),),
        weights=ScoreWeights(length=0, priority=0, owned=0),
    )
    titles = _titles(_sort([_item("A"), _item("B", pin_position=1)], policy))
    assert titles == {"pinned": ["B"], "rest": ["A"]}


def test_unknown_length_takes_the_medium_median() -> None:
    items = [
        _item("Short", length=2),
        _item("Mid", length=10),
        _item("Long", length=30),
        _item("Unknown", length=None),
        _item("A book", medium=Medium.BOOK, length=400),  # its own medium's median
    ]
    entries = {e.item.title: e for group in _sort(items) for e in group.items}
    assert entries["Unknown"].breakdown.est_hours == 10
    assert entries["Unknown"].breakdown.length_estimated
    assert not entries["Mid"].breakdown.length_estimated
    assert entries["A book"].breakdown.est_hours == 10


@pytest.mark.parametrize(
    ("released", "precision", "unreleased"),
    [
        (None, DatePrecision.UNKNOWN, True),
        (date(2020, 1, 1), DatePrecision.UNKNOWN, True),
        (date(2027, 1, 1), DatePrecision.YEAR, True),
        (date(2026, 1, 1), DatePrecision.YEAR, False),
        (date(2026, 12, 1), DatePrecision.MONTH, False),
        (date(2027, 1, 1), DatePrecision.MONTH, True),
        (date(2026, 12, 17), DatePrecision.DAY, True),
        (date(2026, 12, 16), DatePrecision.DAY, False),
    ],
)
def test_unreleased(released: date | None, precision: DatePrecision, unreleased: bool) -> None:
    item = _item("X", release_date=released, release_precision=precision)
    assert is_unreleased(item, TODAY) is unreleased


def test_finished_game_with_unknown_date_stays_finished() -> None:
    item = _item(
        "Old game",
        status=Status.FINISHED,
        release_date=None,
        release_precision=DatePrecision.UNKNOWN,
    )
    assert [group.key for group in _sort([item])] == ["finished"]


def test_descending_keys_keep_missing_values_last() -> None:
    items = [
        _item("Unrated"),
        _item("Good", enjoyment=8),
        _item("Great", enjoyment=10),
        _item("Also great", enjoyment=10),
    ]
    groups = _sort(items, _policy(SortKey(key=SortField.ENJOYMENT, descending=True)))
    assert _titles(groups)["all"] == ["Also great", "Great", "Good", "Unrated"]
    groups = _sort(items, _policy(SortKey(key=SortField.ENJOYMENT)))
    assert _titles(groups)["all"] == ["Good", "Also great", "Great", "Unrated"]


def test_multiple_keys_apply_in_order() -> None:
    items = [
        _item("B", quality=8, finish_date=date(2024, 5, 1)),
        _item("A", quality=8, finish_date=date(2025, 5, 1)),
        _item("C", quality=10, finish_date=date(2020, 1, 1)),
    ]
    policy = _policy(
        SortKey(key=SortField.QUALITY, descending=True),
        SortKey(key=SortField.FINISH_DATE, descending=True),
    )
    assert _titles(_sort(items, policy))["all"] == ["C", "A", "B"]


def test_release_year_and_added_date_keys() -> None:
    items = [
        _item("New", release_date=date(2024, 1, 1), added=datetime(2026, 3, 1)),
        _item("Old", release_date=date(1998, 1, 1), added=datetime(2026, 5, 1)),
        _item("Undated", release_date=None, release_precision=DatePrecision.UNKNOWN),
    ]
    assert _titles(_sort(items, _policy(SortKey(key=SortField.RELEASE_YEAR))))["all"] == [
        "Old",
        "New",
        "Undated",
    ]
    by_added = _sort(items, _policy(SortKey(key=SortField.ADDED_DATE, descending=True)))
    assert _titles(by_added)["all"] == ["Old", "New", "Undated"]


def test_group_keys_must_be_unique() -> None:
    rule = GroupRule(key="a", label="A")
    with pytest.raises(ValueError, match="unique"):
        SortPolicyConfig(
            groups=(rule, rule), sort=(), weights=ScoreWeights(length=0, priority=0, owned=0)
        )
    with pytest.raises(ValueError, match="unique"):
        SortPolicyConfig(
            groups=(GroupRule(key="other", label="X"),),
            sort=(),
            weights=ScoreWeights(length=0, priority=0, owned=0),
        )


def test_default_policies_load() -> None:
    defaults = load_sort_defaults()
    assert defaults.score.unknown_priority == 10
    library, spreadsheet = defaults.policy
    assert (library.name, spreadsheet.name) == ("Library order", "Spreadsheet order")
    assert set(library.default_for) == {"all", *Medium}
    assert spreadsheet.default_for == ()
    policy = spreadsheet
    assert policy.weights == ScoreWeights(length=0.05, priority=1.5, owned=0)
