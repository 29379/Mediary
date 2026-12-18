"""Reading saved pages: the hand-made fixtures shaped like the real pages, plus edge cases."""

from datetime import date
from pathlib import Path

import pytest

from mediary.imports.saved_pages import (
    SavedPagesError,
    SavedRating,
    glitchwave,
    hltb,
    metacritic,
    read_saved_pages,
)
from mediary.imports.saved_pages.importer import conflict_ratings, to_rating
from mediary.imports.saved_pages.page import parse_date, parse_html, read_page
from mediary.imports.saved_pages.settings import site_spec

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "saved_pages"


def fixture(name: str) -> str:
    return (FIXTURES / f"{name}.html").read_text("utf-8")


def rows(found: list[SavedRating]) -> list[tuple[object, ...]]:
    return [(r.key, r.title, r.year, r.value, r.rated_on) for r in found]


def test_glitchwave_collection_page() -> None:
    assert rows(glitchwave.parse(fixture("glitchwave"))) == [
        ("trending-thing", "Trending Thing", None, None, None),  # a sidebar link, no score
        ("outer-wilds", "Outer Wilds", 2019, 4.5, date(2024, 1, 15)),
        ("hollow-knight", "Hollow Knight", 2017, 5.0, date(2023, 3, 2)),
        ("celeste", "Celeste", 2018, 3.5, date(2022, 7, 9)),
        ("noita", "Noita", 2020, None, None),
    ]


def test_metacritic_profile_skips_the_metascore() -> None:
    assert rows(metacritic.parse(fixture("metacritic"))) == [
        ("hades", "Hades", None, 9.0, date(2023, 3, 3)),
        ("the-witcher-3-wild-hunt", "The Witcher 3: Wild Hunt", None, 7.0, None),
        ("untitled-goose-game", "Untitled Goose Game", None, 0.0, None),
    ]


def test_hltb_games_list_reads_ids_from_both_link_forms() -> None:
    assert rows(hltb.parse(fixture("hltb"))) == [
        ("68151", "Outer Wilds", None, 90.0, date(2023, 3, 4)),
        ("10270", "Hollow Knight", None, 85.0, date(2021, 8, 12)),
        ("5203", "Portal 2", None, 0.0, None),
    ]


def test_links_in_scripts_and_unclosed_tags_are_handled() -> None:
    html = """
    <script>document.write('<a href="/game/hidden/">Hidden</a>')</script>
    <ul><li><a href="/game/celeste/">Celeste</a> <img alt="4 stars">
        <li><a href="/game/noita/">Noita</a> <b>3.5 stars</b>
    </ul>"""
    found = read_page(html, site_spec("glitchwave"))
    assert [(r.key, r.value) for r in found] == [("celeste", 4.0), ("noita", 3.5)]


def test_a_card_never_spans_two_games() -> None:
    html = """<div class="row"><a href="/game/a/">A</a><span>2 stars</span>
              <div><a href="/game/b/">B</a></div></div>"""
    found = read_page(html, site_spec("glitchwave"))
    assert [(r.key, r.value) for r in found] == [("a", None), ("b", None)]


def test_tree_keeps_text_and_drops_scripts() -> None:
    root = parse_html("<p>One <b>two</b><script>three</script></p>")
    assert root.text() == "One two"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2024-01-15", date(2024, 1, 15)),
        ("Jan 15, 2024", date(2024, 1, 15)),
        ("January 15 2024", date(2024, 1, 15)),
        ("15 Jan 2024", date(2024, 1, 15)),
        ("Sept 5 2024", None),
        ("--", None),
    ],
)
def test_dates(text: str, expected: date | None) -> None:
    assert parse_date(text) == expected


@pytest.mark.parametrize(
    ("site", "value", "rating"),
    [
        ("glitchwave", 4.5, 9),
        ("glitchwave", 0.5, 1),
        ("metacritic", 7, 7),
        ("metacritic", 0, 1),
        ("hltb", 85, 9),
        ("hltb", 3, 1),
        ("hltb", 100, 10),
        ("hltb", 0, None),
    ],
)
def test_site_scores_become_half_stars(site: str, value: float, rating: int | None) -> None:
    assert to_rating(value, site_spec(site)) == rating


def test_conflict_decisions() -> None:
    mine, theirs = {"source": "spreadsheet", "rating": 8}, {"source": "Metacritic", "rating": 6}
    assert conflict_ratings({"fields": {"quality": mine, "enjoyment": theirs}}) == (8, 6, False)
    assert conflict_ratings({"fields": {"quality": theirs, "enjoyment": theirs}}) == (6, 6, True)
    assert conflict_ratings(theirs) == (6, 6, True)
    assert conflict_ratings({"rating": 11}) is None
    assert conflict_ratings({"fields": {"quality": mine}}) is None


def test_reading_a_folder_merges_pages(tmp_path: Path) -> None:
    (tmp_path / "page1.html").write_text(fixture("glitchwave"), "utf-8")
    (tmp_path / "page2.htm").write_text('<a href="/game/tunic/">Tunic</a> 4 stars', "utf-8")
    (tmp_path / "notes.txt").write_text("not a page", "utf-8")

    keys = [row.key for row in read_saved_pages("glitchwave", tmp_path)]
    assert keys == ["trending-thing", "outer-wilds", "hollow-knight", "celeste", "noita", "tunic"]


def test_unreadable_inputs_say_why(tmp_path: Path) -> None:
    with pytest.raises(SavedPagesError, match="no saved pages"):
        read_saved_pages("hltb", tmp_path)
    with pytest.raises(SavedPagesError, match="no file or folder"):
        read_saved_pages("hltb", tmp_path / "missing.html")
    (tmp_path / "other.html").write_text(fixture("glitchwave"), "utf-8")
    with pytest.raises(SavedPagesError, match="no HowLongToBeat games"):
        read_saved_pages("hltb", tmp_path)
    with pytest.raises(SavedPagesError, match="unknown site"):
        read_saved_pages("letterboxd", tmp_path)
