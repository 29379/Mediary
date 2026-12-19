"""TITLE TILE: the generated placeholder shown wherever a COVER is missing (README §8)."""

import colorsys
import hashlib
from collections.abc import Sequence
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from mediary.covers.settings import TitleTileSettings, load_cover_settings

type Font = ImageFont.FreeTypeFont | ImageFont.ImageFont
type Rgb = tuple[int, int, int]

_ELLIPSIS = "…"


def tile_colour(title: str, settings: TitleTileSettings | None = None) -> Rgb:
    """A stable background colour: the hue comes from a hash of the title."""
    settings = settings or load_cover_settings().title_tile
    digest = hashlib.sha256(title.strip().casefold().encode("utf-8")).digest()
    hue = int.from_bytes(digest[:4], "big") / 2**32
    red, green, blue = colorsys.hls_to_rgb(hue, settings.lightness, settings.saturation)
    return round(red * 255), round(green * 255), round(blue * 255)


def text_colour(background: Rgb) -> Rgb:
    red, green, blue = background
    luminance = (0.299 * red + 0.587 * green + 0.114 * blue) / 255
    return (20, 20, 20) if luminance > 0.6 else (245, 245, 245)


def render_title_tile(
    title: str,
    year: int | None,
    size: tuple[int, int],
    settings: TitleTileSettings | None = None,
) -> Image.Image:
    """Title (wrapped, centred) and year on the title's colour, at `size` (the medium's ratio)."""
    settings = settings or load_cover_settings().title_tile
    width, height = size
    background = tile_colour(title, settings)
    ink = text_colour(background)
    image = Image.new("RGB", size, background)
    draw = ImageDraw.Draw(image)

    margin = round(width * settings.margin)
    title_px = max(8, round(width * settings.title_size))
    year_px = max(6, round(title_px * 0.7))
    title_font = load_font(settings.font_path, settings.font_fallbacks, title_px)
    year_font = load_font(settings.font_path, settings.font_fallbacks, year_px)
    line_height = round(title_px * 1.2)
    year_text = str(year) if year is not None else ""
    year_height = round(year_px * 1.6) if year_text else 0

    max_lines = max(1, (height - 2 * margin - year_height) // line_height)
    lines = wrap(title.strip() or "?", title_font, width - 2 * margin, draw, max_lines)
    block = len(lines) * line_height + year_height
    y = (height - block) // 2
    for line in lines:
        draw.text((width / 2, y), line, font=title_font, fill=ink, anchor="ma")
        y += line_height
    if year_text:
        draw.text(
            (width / 2, y + round(year_px * 0.6)), year_text, font=year_font, fill=ink, anchor="ma"
        )
    return image


def wrap(
    text: str, font: Font, max_width: int, draw: ImageDraw.ImageDraw, max_lines: int
) -> list[str]:
    """Greedy word wrap; over-long words are split, and overflow ends in an ellipsis."""

    def fits(candidate: str) -> bool:
        return draw.textlength(candidate, font=font) <= max_width

    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}" if current else word
        if fits(candidate):
            current = candidate
            continue
        if current:
            lines.append(current)
        current = word
        while not fits(current) and len(current) > 1:
            cut = len(current) - 1
            while cut > 1 and not fits(current[:cut]):
                cut -= 1
            lines.append(current[:cut])
            current = current[cut:]
    if current:
        lines.append(current)

    if len(lines) <= max_lines:
        return lines
    kept = lines[:max_lines]
    last = kept[-1]
    while last and not fits(last + _ELLIPSIS):
        last = last[:-1]
    kept[-1] = last.rstrip() + _ELLIPSIS
    return kept


def font_file(path: str, fallbacks: Sequence[str]) -> str | None:
    """The TrueType file to draw with: `path` when set, else the first fallback that exists.
    None means Pillow's built-in font, which lacks Polish letters (S8.4)."""
    if path:
        return path
    return next((candidate for candidate in fallbacks if Path(candidate).is_file()), None)


def load_font(path: str, fallbacks: Sequence[str], size: int) -> Font:
    found = font_file(path, fallbacks)
    if found is not None:
        return ImageFont.truetype(found, size)
    return ImageFont.load_default(size)
