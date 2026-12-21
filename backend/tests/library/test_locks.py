"""Locked WORK fields (stage 29): the pure helper every WORK writer calls."""

from datetime import date

import pytest

from mediary.library import locks
from mediary.library.enums import DatePrecision, Medium
from mediary.library.models import Work, WorkExternalId


def work(**fields: object) -> Work:
    fields.setdefault("original_title", "Super Mario Oddyssey")
    fields.setdefault("release_precision", DatePrecision.UNKNOWN)
    return Work(medium=Medium.GAME, details={"developers": ["Nintendo"]}, **fields)


def test_a_writer_sets_an_unlocked_field() -> None:
    game = work()
    assert locks.write(game, "length", 12.5) is True
    assert game.length == 12.5
    assert locks.write(game, "length", 12.5) is False  # unchanged


def test_an_edit_locks_and_keeps_the_value_it_had_as_fetched() -> None:
    game = work(length=12.5)
    locks.edit(game, "length", 20.0)

    assert game.length == 20.0
    assert locks.locks(game) == {"length": 12.5}
    assert game.details["developers"] == ["Nintendo"]  # other details untouched
    # A second edit keeps the first fetched value.
    locks.edit(game, "length", 25.0)
    assert locks.locks(game) == {"length": 12.5}


def test_a_writer_keeps_the_edit_records_the_new_fetched_value_and_reports_it() -> None:
    game = work(length=12.5)
    locks.edit(game, "length", 20.0)
    kept: list[str] = []

    assert locks.write(game, "length", 14.0, kept.append) is False

    assert game.length == 20.0
    assert locks.locks(game) == {"length": 14.0}
    assert kept == [locks.KEPT]
    # Writing the user's own value is no conflict.
    assert locks.write(game, "length", 20.0, kept.append) is False
    assert kept == [locks.KEPT]


def test_revert_restores_the_fetched_value_and_unlocks() -> None:
    game = work(length=12.5)
    locks.edit(game, "length", 20.0)
    locks.write(game, "length", 14.0)

    locks.revert(game, "length")

    assert game.length == 14.0
    assert locks.locks(game) == {}
    assert "locks" not in game.details
    assert locks.write(game, "length", 15.0) is True  # unlocked again


def test_release_dates_lock_with_their_precision() -> None:
    game = work(release_date=date(2017, 1, 1), release_precision=DatePrecision.YEAR)
    locks.edit(game, "release_date", (date(2017, 10, 27), DatePrecision.DAY))

    assert locks.locks(game) == {"release_date": {"date": "2017-01-01", "precision": "year"}}
    assert locks.write(game, "release_date", (date(2018, 1, 1), DatePrecision.YEAR)) is False
    assert (game.release_date, game.release_precision) == (date(2017, 10, 27), DatePrecision.DAY)

    locks.revert(game, "release_date")
    assert (game.release_date, game.release_precision) == (date(2018, 1, 1), DatePrecision.YEAR)


def test_an_empty_value_can_be_locked() -> None:
    game = work(polish_title="Zła nazwa")
    locks.edit(game, "polish_title", None)

    assert locks.write(game, "polish_title", "Zła nazwa") is False
    assert game.polish_title is None


def test_id_locks_stop_writers_adding_that_source() -> None:
    game = work()
    assert locks.may_add_id(game, "steam")
    game.external_ids.append(WorkExternalId(source="rawg", value="mario"))
    assert not locks.may_add_id(game, "rawg")  # already has one

    locks.lock_id(game, "steam")
    assert not locks.may_add_id(game, "steam")
    locks.revert(game, "ids:steam")
    assert locks.may_add_id(game, "steam")


def test_public_details_hide_the_bookkeeping() -> None:
    game = work()
    locks.edit(game, "original_title", "Super Mario Odyssey")
    assert locks.public_details(game.details) == {"developers": ["Nintendo"]}


def test_unknown_fields_cannot_be_locked() -> None:
    with pytest.raises(ValueError, match="cannot be locked"):
        locks.edit(work(), "priority", 3)
