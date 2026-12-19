from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from mediary.covers.settings import load_cover_settings
from mediary.covers.title_tile import (
    font_file,
    load_font,
    render_title_tile,
    text_colour,
    tile_colour,
    wrap,
)
from mediary.library.enums import Medium
from mediary.library.media import load_media_settings
from mediary.tierlists.settings import load_tierlist_settings


def test_tile_has_the_requested_size_for_every_medium() -> None:
    for medium, settings in load_media_settings().items():
        size = settings.cover_sizes.full
        tile = render_title_tile(f"A {medium.value} title", 2020, size)
        assert tile.size == size
        assert tile.mode == "RGB"


def test_colour_is_stable_and_follows_the_title() -> None:
    assert tile_colour("Outer Wilds") == tile_colour("  outer wilds ")
    assert tile_colour("Outer Wilds") != tile_colour("Hollow Knight")


def test_tile_is_deterministic_and_draws_text() -> None:
    size = load_media_settings()[Medium.GAME].cover_sizes.tile
    first = render_title_tile("Wiedźmin 3: Dziki Gon", 2015, size)
    second = render_title_tile("Wiedźmin 3: Dziki Gon", 2015, size)

    assert first.tobytes() == second.tobytes()
    background = tile_colour("Wiedźmin 3: Dziki Gon")
    assert first.getpixel((0, 0)) == background
    colours = first.getcolors(maxcolors=100_000) or []
    assert len(colours) > 1  # something besides the background was drawn


def test_missing_year_and_empty_title_still_render() -> None:
    tile = render_title_tile("", None, (120, 90))

    assert tile.size == (120, 90)


def test_text_colour_contrasts_with_the_background() -> None:
    assert text_colour((250, 250, 250)) == (20, 20, 20)
    assert text_colour((30, 30, 60)) == (245, 245, 245)


def test_wrap_splits_long_text_and_ends_overflow_with_an_ellipsis() -> None:
    font = ImageFont.load_default(20)
    draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))

    lines = wrap("one two three four five six seven eight nine ten", font, 120, draw, 2)

    assert len(lines) == 2
    assert lines[-1].endswith("…")
    assert all(draw.textlength(line, font=font) <= 120 for line in lines)


def test_wrap_breaks_a_word_longer_than_the_line() -> None:
    font = ImageFont.load_default(20)
    draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))

    lines = wrap("Supercalifragilisticexpialidocious", font, 100, draw, 10)

    assert len(lines) > 1
    assert "".join(lines) == "Supercalifragilisticexpialidocious"


def test_font_file_prefers_the_path_then_the_first_existing_fallback(tmp_path: Path) -> None:
    present = tmp_path / "present.ttf"
    present.write_bytes(b"")
    missing = str(tmp_path / "missing.ttf")
    assert font_file("custom.ttf", [str(present)]) == "custom.ttf"
    assert font_file("", [missing, str(present)]) == str(present)
    assert font_file("", [missing]) is None


def test_defaults_list_font_fallbacks_for_tiles_and_tier_lists() -> None:
    assert load_cover_settings().title_tile.font_fallbacks
    assert load_tierlist_settings().export.font_fallbacks


def test_polish_letters_get_their_own_glyphs_with_the_default_fonts() -> None:
    """S8.4: with Pillow's built-in font, ż / ł / ę were dropped and the tile was unreadable."""
    settings = load_cover_settings().title_tile
    if font_file(settings.font_path, settings.font_fallbacks) is None:
        pytest.skip("no fallback font on this machine")
    font = load_font(settings.font_path, settings.font_fallbacks, 40)
    for plain, polish in [("z", "ż"), ("l", "ł"), ("e", "ę")]:
        assert font.getmask(polish).getbbox() is not None
        assert bytes(font.getmask(polish)) != bytes(font.getmask(plain))
