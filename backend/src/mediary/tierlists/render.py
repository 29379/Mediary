"""PNG export of a TIER LIST or RANKING, drawn with Pillow (README §6).

`plan_layout` is pure geometry: a fixed width, an optional header with the list's name, then one
row per tier (label column + tiles that wrap onto more lines) or, for a RANKING, one row of
tiles with their rank. `render` draws the plan with the given tile images.
"""

import io
import math
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from mediary.covers.title_tile import text_colour, wrap
from mediary.tierlists.settings import ExportSettings, hex_to_rgb

type Box = tuple[int, int, int, int]
type Font = ImageFont.FreeTypeFont | ImageFont.ImageFont


@dataclass(frozen=True)
class ExportRow:
    label: str | None  # None for a RANKING
    colour: str | None  # "#rrggbb"
    tiles: tuple[Image.Image, ...]


@dataclass(frozen=True)
class ExportList:
    title: str
    ranked: bool  # a RANKING: one unlabelled row, tiles numbered from 1
    tile_size: tuple[int, int]
    rows: tuple[ExportRow, ...]


@dataclass(frozen=True)
class LabelBox:
    box: Box
    label: str
    colour: str


@dataclass(frozen=True)
class Plan:
    size: tuple[int, int]
    header: Box | None
    labels: tuple[LabelBox, ...]
    tiles: tuple[Box, ...]  # in row order, then tile order


def plan_layout(export: ExportList, settings: ExportSettings) -> Plan:
    width, gap = settings.width, settings.gap
    tile_width, tile_height = export.tile_size
    left = 0 if export.ranked else settings.label_width
    per_line = max(1, (width - left - gap) // (tile_width + gap))

    header = (0, 0, width, settings.header_height) if settings.header_height else None
    y = settings.header_height
    labels: list[LabelBox] = []
    tiles: list[Box] = []
    for index, row in enumerate(export.rows):
        if index:
            y += gap  # a background line between tiers
        lines = max(1, math.ceil(len(row.tiles) / per_line))
        height = lines * tile_height + (lines + 1) * gap
        if not export.ranked:
            labels.append(
                LabelBox((0, y, left, y + height), row.label or "", row.colour or "#808080")
            )
        for number in range(len(row.tiles)):
            line, column = divmod(number, per_line)
            x = left + gap + column * (tile_width + gap)
            top = y + gap + line * (tile_height + gap)
            tiles.append((x, top, x + tile_width, top + tile_height))
        y += height
    return Plan((width, y), header, tuple(labels), tuple(tiles))


def render(export: ExportList, settings: ExportSettings) -> Image.Image:
    plan = plan_layout(export, settings)
    image = Image.new("RGB", plan.size, hex_to_rgb(settings.background))
    draw = ImageDraw.Draw(image)
    ink = hex_to_rgb(settings.header_colour)

    if plan.header is not None:
        font = _font(settings.font_path, settings.header_size)
        left, top, right, bottom = plan.header
        title = _fit(export.title, font, right - left - 4 * settings.gap, draw)
        draw.text(
            (left + 4 * settings.gap, (top + bottom) / 2), title, font=font, fill=ink, anchor="lm"
        )

    label_font = _font(settings.font_path, settings.label_size)
    for label in plan.labels:
        _draw_label(draw, label, label_font, settings.gap)

    rank_font = _font(settings.font_path, settings.rank_size)
    tile_images = [tile for row in export.rows for tile in row.tiles]
    for rank, (box, tile) in enumerate(zip(plan.tiles, tile_images, strict=True), start=1):
        size = (box[2] - box[0], box[3] - box[1])
        image.paste(tile if tile.size == size else tile.resize(size), box[:2])
        if export.ranked:
            _draw_rank(draw, box, str(rank), rank_font, settings)
    return image


def encode_png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def _draw_label(draw: ImageDraw.ImageDraw, label: LabelBox, font: Font, gap: int) -> None:
    left, top, right, bottom = label.box
    background = hex_to_rgb(label.colour)
    draw.rectangle((left, top, right - 1, bottom - 1), fill=background)
    line_height = round(_line_height(font) * 1.15)
    max_lines = max(1, (bottom - top - 2 * gap) // line_height)
    lines = wrap(label.label or " ", font, right - left - 2 * gap, draw, max_lines)
    y = (top + bottom) / 2 - line_height * len(lines) / 2
    for line in lines:
        draw.text(
            ((left + right) / 2, y), line, font=font, fill=text_colour(background), anchor="ma"
        )
        y += line_height


def _draw_rank(
    draw: ImageDraw.ImageDraw, box: Box, text: str, font: Font, settings: ExportSettings
) -> None:
    padding = max(2, settings.rank_size // 4)
    width = round(draw.textlength(text, font=font)) + 2 * padding
    height = _line_height(font) + 2 * padding
    left, top = box[0], box[1]
    draw.rectangle((left, top, left + width, top + height), fill=hex_to_rgb(settings.background))
    draw.text(
        (left + width / 2, top + height / 2),
        text,
        font=font,
        fill=hex_to_rgb(settings.header_colour),
        anchor="mm",
    )


def _fit(text: str, font: Font, max_width: int, draw: ImageDraw.ImageDraw) -> str:
    lines = wrap(text.strip() or " ", font, max_width, draw, 1)
    return lines[0] if lines else ""


def _line_height(font: Font) -> int:
    _, top, _, bottom = font.getbbox("Ag")
    return int(bottom - top)


def _font(path: str, size: int) -> Font:
    if path:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)
