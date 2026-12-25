from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from mediary.imports.side_dataset import run_import
from mediary.side_datasets import service
from mediary.side_datasets.models import SideDataset, SideItem
from tests.imports.side_dataset.workbooks import ITEMS, MakeBosses

DATASET = "FromSoftware bosses"


def _items(db: Session) -> list[tuple[str, str, str, int, int]]:
    dataset = service.find_dataset(db, DATASET)
    assert dataset is not None
    return [
        (item.subject.label, item.name, item.category, item.rating, item.play_order)
        for item in service.list_items(db, dataset)
    ]


def test_first_import(sessions: sessionmaker[Session], make_bosses: MakeBosses) -> None:
    result = run_import(sessions, make_bosses(), dry_run=False)

    assert result.first_import
    assert result.dataset_id is not None
    assert result.changes == []
    report = result.report
    assert (report.read, report.created, report.skipped) == (5, 5, 0)
    assert report.counts == {"items Game A": 3, "items Game B": 2}
    with sessions() as db:
        dataset = service.find_dataset(db, DATASET)
        assert dataset is not None
        assert (dataset.rating_min, dataset.rating_max, dataset.zero_unrated) == (1, 6, True)
        assert service.parameters_of(dataset).small_sample_n == 8
        assert [(s.label, s.short_label, s.position) for s in dataset.subjects] == [
            ("Game A", "GA", 0),
            ("Game B", "GB", 1),
            ("Game C", "GC", 2),
        ]
        assert [d.category for d in dataset.dictionary][-1] == "Chalice Dungeons"
        # Per-subject file order → PLAY ORDER; the 0-rated row is kept.
        assert _items(db) == [
            ("Game A", "First", "Main", 4, 0),
            ("Game A", "Second", "Optional", 0, 1),
            ("Game A", "Third", "DLC - Main", 2, 2),
            ("Game B", "Opener", "Chalice Dungeons", 6, 0),
            ("Game B", "Closer", "Main", 1, 1),
        ]


def test_dry_run_changes_nothing(sessions: sessionmaker[Session], make_bosses: MakeBosses) -> None:
    result = run_import(sessions, make_bosses(), dry_run=True)

    assert result.report.created == 5
    assert result.dataset_id is None
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(SideDataset)) == 0


def test_reimport_appends_and_returns_a_diff(
    sessions: sessionmaker[Session], make_bosses: MakeBosses
) -> None:
    run_import(sessions, make_bosses(), dry_run=False)
    # The user reorders Game A in the app: Third, First, Second.
    with sessions.begin() as db:
        dataset = service.find_dataset(db, DATASET)
        assert dataset is not None
        game_a = dataset.subjects[0]
        first, second, third = game_a.items
        service.reorder_items(db, game_a, [third.id, first.id, second.id])

    changed = [
        ["Game A", None, "First", "Optional", 4.0],  # category changed
        ["Game A", None, "Second", "Optional", 5.0],  # rated now
        ["Game B", None, "Opener", "Chalice Dungeons", 6.0],  # empty image: no change
        ["Game A", None, "Third", "DLC - Main", 2.0],
        ["Game B", None, "Closer", "Main", 1.0],
        ["Game A", None, "Fourth", "Main", 3.0],  # new
        ["Game E", None, "Newcomer", "Main", 5.0],  # new subject
    ]
    result = run_import(sessions, make_bosses(items=changed), dry_run=False)

    assert not result.first_import
    report = result.report
    assert (report.read, report.created, report.updated, report.skipped) == (7, 2, 2, 3)
    assert report.counts["subjects added"] == 1
    assert [(c.item, c.field, c.old, c.new) for c in result.changes] == [
        ("First", "category", "Main", "Optional"),
        ("Second", "rating", 0, 5),
    ]
    with sessions() as db:
        # Changes are not applied yet, the app's order is untouched, new items go last.
        assert _items(db) == [
            ("Game A", "Third", "DLC - Main", 2, 0),
            ("Game A", "First", "Main", 4, 1),
            ("Game A", "Second", "Optional", 0, 2),
            ("Game A", "Fourth", "Main", 3, 3),
            ("Game B", "Opener", "Chalice Dungeons", 6, 0),
            ("Game B", "Closer", "Main", 1, 1),
            ("Game E", "Newcomer", "Main", 5, 0),
        ]

    assert result.dataset_id is not None
    with sessions.begin() as db:
        dataset = service.get_dataset(db, result.dataset_id)
        assert dataset is not None
        assert service.apply_changes(db, dataset, result.changes) == 2
    with sessions() as db:
        assert _items(db)[1:3] == [
            ("Game A", "First", "Optional", 4, 1),
            ("Game A", "Second", "Optional", 5, 2),
        ]

    again = run_import(sessions, make_bosses(items=changed), dry_run=False)
    assert again.changes == []
    assert (again.report.created, again.report.skipped) == (0, 7)


def test_reimport_reports_items_only_in_the_app(
    sessions: sessionmaker[Session], make_bosses: MakeBosses
) -> None:
    run_import(sessions, make_bosses(), dry_run=False)
    result = run_import(sessions, make_bosses(items=ITEMS[:3]), dry_run=False)

    assert result.report.counts["items only in the app"] == 2
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(SideItem)) == 5  # nothing deleted


def test_reimport_never_proposes_to_replace_an_uploaded_image(
    sessions: sessionmaker[Session], make_bosses: MakeBosses
) -> None:
    run_import(sessions, make_bosses(), dry_run=False)
    uploaded = "upload:" + "a" * 64 + ".png"
    with sessions.begin() as db:
        opener = db.scalars(select(SideItem).where(SideItem.name == "Opener")).one()
        opener.image_path = uploaded
        closer = db.scalars(select(SideItem).where(SideItem.name == "Closer")).one()
        closer.image_path = "img/old.png"

    items = [
        [row[0], "img/new.png" if row[2] in ("Opener", "Closer") else row[1], *row[2:]]
        for row in ITEMS
    ]
    result = run_import(sessions, make_bosses(items=items), dry_run=True)

    assert [(c.item, c.field, c.old, c.new) for c in result.changes] == [
        ("Closer", "image_path", "img/old.png", "img/new.png"),
    ]


def test_csv_first_import_has_default_parameters(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    path = tmp_path / "bosses.csv"
    path.write_text("Game,Image,Boss,Category,Rating\nGame A,,First,Main,4\n", "utf-8")

    result = run_import(sessions, path, dry_run=False)

    assert result.report.created == 1
    with sessions() as db:
        dataset = service.find_dataset(db, DATASET)
        assert dataset is not None
        assert dataset.dictionary == []
        assert service.parameters_of(dataset).small_sample_n == 10


def test_a_new_category_lands_in_the_english_group(
    sessions: sessionmaker[Session], make_bosses: MakeBosses
) -> None:
    """Stage 45: labels are stored in English, so a re-import's new category with the sheet's
    `Opcjonalni` joins the existing `Optional` group (no third group)."""
    from tests.imports.side_dataset.workbooks import DICTIONARY

    run_import(sessions, make_bosses(), dry_run=False)
    dictionary = [list(row) for row in DICTIONARY]
    dictionary.insert(5, ["DLC - Optional", "Opcjonalni", "DLC"])
    run_import(sessions, make_bosses(dictionary=dictionary), dry_run=False)

    with sessions() as db:
        dataset = service.find_dataset(db, DATASET)
        assert dataset is not None
        rows = [(d.category, d.group, d.source) for d in dataset.dictionary]
        assert rows[-1] == ("DLC - Optional", "Optional", "DLC")
        assert list(dict.fromkeys(d.group for d in dataset.dictionary)) == ["Main", "Optional"]
        assert list(dict.fromkeys(d.source for d in dataset.dictionary)) == ["Base game", "DLC"]
