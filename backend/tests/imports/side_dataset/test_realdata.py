"""The real boss sheets (skipped when local_files/Gaming backlog.xlsx is absent)."""

import pytest
from sqlalchemy.orm import Session, sessionmaker

from mediary.imports.side_dataset import run_import
from mediary.side_datasets import service
from tests.conftest import REAL_SPREADSHEET

PER_GAME = {
    "Demon's Souls": 18,
    "Dark Souls 1": 26,
    "Dark Souls 2": 41,
    "Dark Souls 3": 25,
    "Bloodborne": 37,
    "Sekiro: Shadows Die Twice": 30,
    "Elden Ring": 89,
}


@pytest.mark.realdata
def test_real_boss_sheets(sessions: sessionmaker[Session]) -> None:
    result = run_import(sessions, REAL_SPREADSHEET, dry_run=False)

    report = result.report
    assert (report.read, report.created, report.skipped) == (266, 266, 0)
    assert report.warnings == []
    assert {name.removeprefix("items "): n for name, n in report.counts.items()} == PER_GAME
    with sessions() as db:
        dataset = service.find_dataset(db, "FromSoftware bosses")
        assert dataset is not None
        assert [s.label for s in dataset.subjects] == list(PER_GAME)
        assert [s.short_label for s in dataset.subjects] == [
            "DeS", "DS1", "DS2", "DS3", "BB", "Sekiro", "ER",
        ]  # fmt: skip
        groups = {entry.category: entry.group for entry in dataset.dictionary}
        assert groups["Chalice Dungeons"] == groups["Optional"]
        assert service.parameters_of(dataset).model_dump() == {
            "min_valid_rating": 1,
            "small_sample_n": 10,
            "window_half_width": 0.15,
            "min_items_per_window": 3,
            "moving_average_half_window": 2,
        }
        items = service.list_items(db, dataset)
        assert sum(item.rating == 0 for item in items) == 79

    again = run_import(sessions, REAL_SPREADSHEET, dry_run=False)
    assert (again.report.created, again.report.skipped, again.changes) == (0, 266, [])
