import pytest

from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.hall_of_fame.rules import (
    ListFullError,
    OverCapError,
    add_period_favourite,
    add_to_all_time,
    is_over_cap,
    remove_and_renumber,
)
from mediary.library.enums import Medium
from mediary.library.models import Entry, Period, Work
from mediary.library.rules import new_entry


def game(title: str) -> Entry:
    return new_entry(Work(medium=Medium.GAME, original_title=title))


def fill_all_time(count: int) -> list[AllTimeItem]:
    items: list[AllTimeItem] = []
    for index in range(count):
        items.append(add_to_all_time(items, game(f"Game {index}"), cap=count))
    return items


def test_adding_appends_with_the_entrys_medium() -> None:
    item = add_to_all_time([], game("Outer Wilds"), cap=10)

    assert (item.medium, item.position) == (Medium.GAME, 0)


def test_adding_an_entry_already_on_the_list_returns_it() -> None:
    items = fill_all_time(3)

    assert add_to_all_time(items, items[1].entry, cap=3) is items[1]


def test_adding_to_a_full_list_raises_with_candidates() -> None:
    items = fill_all_time(3)

    with pytest.raises(ListFullError) as raised:
        add_to_all_time(items, game("One too many"), cap=3)

    assert raised.value.candidates_to_remove == tuple(items)


def test_import_may_exceed_the_cap_and_blocks_adds_until_trimmed() -> None:
    items = fill_all_time(3)
    items.append(add_to_all_time(items, game("Imported"), cap=3, allow_over_cap=True))
    assert is_over_cap(len(items), cap=3)

    with pytest.raises(OverCapError):
        add_to_all_time(items, game("Blocked"), cap=3)

    items = remove_and_renumber(items, items[0])
    assert not is_over_cap(len(items), cap=3)
    assert [item.position for item in items] == [0, 1, 2]
    with pytest.raises(ListFullError):  # trimmed to the cap: full, no longer over it
        add_to_all_time(items, game("Still full"), cap=3)


def test_period_favourites_follow_the_same_caps() -> None:
    period = Period(name="Childhood")
    favourites: list[PeriodFavourite] = []
    for index in range(2):
        entry = game(f"Game {index}")
        favourites.append(add_period_favourite(favourites, period, entry.sessions[0], cap=2))

    assert [(f.medium, f.position, f.period) for f in favourites] == [
        (Medium.GAME, 0, period),
        (Medium.GAME, 1, period),
    ]
    assert add_period_favourite(favourites, period, favourites[0].session, cap=2) is favourites[0]
    with pytest.raises(ListFullError):
        add_period_favourite(favourites, period, game("Third").sessions[0], cap=2)

    extra = add_period_favourite(
        favourites, period, game("Imported").sessions[0], cap=2, allow_over_cap=True
    )
    with pytest.raises(OverCapError):
        add_period_favourite([*favourites, extra], period, game("Blocked").sessions[0], cap=2)
