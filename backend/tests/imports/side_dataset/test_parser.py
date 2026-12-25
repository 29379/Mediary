from pathlib import Path

import pytest

from mediary.imports.side_dataset.parser import parse_csv, parse_file
from mediary.imports.spreadsheet.reader import SpreadsheetError
from tests.imports.side_dataset.workbooks import DICTIONARY, ITEMS, MakeBosses
from tests.imports.spreadsheet.conftest import write_xlsx


def test_workbook_items_dictionary_subjects_parameters(make_bosses: MakeBosses) -> None:
    parsed = parse_file(make_bosses())

    assert [(i.subject, i.name, i.category, i.rating) for i in parsed.items] == [
        ("Game A", "First", "Main", 4),
        ("Game A", "Second", "Optional", 0),  # 0 = not rated, kept
        ("Game B", "Opener", "Chalice Dungeons", 6),
        ("Game A", "Third", "DLC - Main", 2),
        ("Game B", "Closer", "Main", 1),
    ]
    assert parsed.items[2].image_path == "img/b1.png"
    assert parsed.items[0].location == "FS Bosses - Database!2"
    # The note row (category only) is not a dictionary row; Chalice → the Optional group.
    # Stage 45: the sheet's Polish group / source labels are stored in English.
    assert [(c.category, c.group, c.source) for c in parsed.dictionary] == [
        ("Main", "Main", "Base game"),
        ("Optional", "Optional", "Base game"),
        ("DLC - Main", "Main", "DLC"),
        ("Chalice Dungeons", "Optional", "Base game"),
    ]
    # Slots in sheet order, including a slot with no items yet.
    assert [(s.label, s.short_label) for s in parsed.subjects] == [
        ("Game A", "GA"),
        ("Game B", "GB"),
        ("Game C", "GC"),
    ]
    assert parsed.parameters is not None
    assert parsed.parameters.model_dump() == {
        "min_valid_rating": 1,
        "small_sample_n": 8,
        "window_half_width": 0.2,
        "min_items_per_window": 2,
        "moving_average_half_window": 1,
    }
    assert parsed.warnings == []


def test_bad_rows_are_skipped_with_warnings(make_bosses: MakeBosses) -> None:
    items = [
        *ITEMS,
        ["Game A", None, "Bad", "Main", 7.0],
        ["Game A", None, "Half", "Main", 2.5],
        ["Game A", None, None, "Main", 2.0],
        ["Game A", None, "First", "Main", 3.0],  # a duplicate name within the subject
        ["Game D", None, "Stray", "Unknown cat", 3.0],
        [None, None, None, None, None],
    ]
    parsed = parse_file(make_bosses(items=items))

    assert len(parsed.items) == 6
    assert parsed.skipped == 4
    assert [s.label for s in parsed.subjects][-1] == "Game D"
    text = "\n".join(parsed.warnings)
    assert "off the scale 1 to 6" in text
    assert "not a whole number" in text
    assert "needs a subject, a name and a category" in text
    assert "already has an item 'First'" in text
    assert "Game D has no short label" in text
    assert "category 'Unknown cat' is not in the dictionary" in text


def test_missing_parameter_keeps_the_default(make_bosses: MakeBosses) -> None:
    dictionary = [row[:7] for row in DICTIONARY]  # no parameter table at all → no column
    with pytest.raises(SpreadsheetError, match="no column for: parameter, value"):
        parse_file(make_bosses(dictionary=dictionary))

    partial = [row if i != 2 else [*row[:7], None, None] for i, row in enumerate(DICTIONARY)]
    parsed = parse_file(make_bosses(dictionary=partial))
    assert parsed.parameters is not None
    assert parsed.parameters.small_sample_n == 10  # side_datasets.toml default
    assert parsed.warnings == ["parameter small_sample_n not found in the sheet; using the default"]


def test_missing_item_column_is_an_error(tmp_path: Path) -> None:
    path = write_xlsx(
        tmp_path / "x.xlsx",
        {"FS Bosses - Database": [["Game", "Boss"]], "Słownik": DICTIONARY},
    )
    with pytest.raises(SpreadsheetError, match="category, rating"):
        parse_file(path)


def test_csv_items(tmp_path: Path) -> None:
    path = tmp_path / "bosses.csv"
    path.write_text(
        "\ufeffGame;Image;Boss;Category;Rating\n"
        "Game A;;First;Main;4\n"
        "Game A;;Second;Optional;0\n"
        "Game B;;Only;Main;5\n",
        "utf-8",
    )
    parsed = parse_csv(path)

    assert [(i.subject, i.name, i.rating) for i in parsed.items] == [
        ("Game A", "First", 4),
        ("Game A", "Second", 0),
        ("Game B", "Only", 5),
    ]
    assert parsed.items[0].location == "bosses.csv:2"
    assert [s.label for s in parsed.subjects] == ["Game A", "Game B"]
    assert parsed.dictionary == []
    assert parsed.parameters is None
    assert parsed.warnings == []


def test_csv_quoted_field_with_a_line_break(tmp_path: Path) -> None:
    """K.13: a quoted field may span lines; locations stay on the row's first line."""
    path = tmp_path / "bosses.csv"
    path.write_text(
        'Game,Image,Boss,Category,Rating\nGame A,,"Two-line\nboss",Main,4\nGame A,,Next,Main,5\n',
        "utf-8",
    )
    parsed = parse_csv(path)

    assert [(i.name, i.rating) for i in parsed.items] == [("Two-line boss", 4), ("Next", 5)]
    assert [i.location for i in parsed.items] == ["bosses.csv:2", "bosses.csv:4"]


def test_an_unknown_dictionary_label_is_kept(make_bosses: MakeBosses) -> None:
    dictionary = [list(row) for row in DICTIONARY]
    dictionary[2][1] = "Poboczni"  # no translation for it
    parsed = parse_file(make_bosses(dictionary=dictionary))

    assert [(c.category, c.group) for c in parsed.dictionary][:2] == [
        ("Main", "Main"),
        ("Optional", "Poboczni"),
    ]
