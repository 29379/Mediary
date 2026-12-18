"""Synthetic boss workbooks in the real layout (header texts from defaults/fs_bosses.toml)."""

from collections.abc import Callable, Sequence
from pathlib import Path

from tests.imports.spreadsheet.conftest import Cell, write_xlsx

ITEM_HEADER: list[Cell] = ["Game", "Image", "Boss", "Category", "Rating"]

DICTIONARY: list[list[Cell]] = [
    ["Kategoria", "Grupa", "Źródło", None, "Gra (slot)", "Skrót", None, "Parametr", "Wartość"],
    ["Main", "Główni", "Podstawka", None, "Game A", "GA", None, "Najniższa ważna ocena (0)", 1.0],
    ["Optional", "Opcjonalni", "Podstawka", None, "Game B", "GB", None, "Próg małej próby", 8.0],
    [
        "DLC - Main",
        "Główni",
        "DLC",
        None,
        "Game C",
        "GC",
        None,
        "Półszerokość okna wygładzania (ułamek)",
        0.2,
    ],
    [
        "Chalice Dungeons",
        "Opcjonalni",
        "Podstawka",
        None,
        None,
        None,
        None,
        "Min. bossów w oknie",
        2.0,
    ],
    [None, None, None, None, None, None, None, "Półokno średniej ruchomej (bossów)", 1.0],
    ["A note row with only a category cell."],
    [None, None, None, None, None, None, None, "Skala ocen: 1 … 6 (no value)"],
]

ITEMS: list[list[Cell]] = [
    ["Game A", None, "First", "Main", 4.0],
    ["Game A", None, "Second", "Optional", 0.0],
    ["Game B", "img/b1.png", "Opener", "Chalice Dungeons", 6.0],
    ["Game A", None, "Third", "DLC - Main", 2.0],
    ["Game B", None, "Closer", "Main", 1.0],
]

type MakeBosses = Callable[..., Path]


def bosses_factory(tmp_path: Path) -> MakeBosses:
    """Write a workbook with the items sheet (header + `items`) and the dictionary sheet."""
    counter = iter(range(1000))

    def make(
        items: Sequence[Sequence[Cell]] = ITEMS,
        dictionary: Sequence[Sequence[Cell]] = DICTIONARY,
    ) -> Path:
        path = tmp_path / f"bosses{next(counter)}.xlsx"
        return write_xlsx(
            path,
            {
                "Other sheet": [["x"]],
                "FS Bosses - Database": [ITEM_HEADER, *items],
                "Słownik": dictionary,
            },
        )

    return make
