"""Pure TIER LIST logic: moves, the scope filter and the PNG layout."""

import io
import uuid

import pytest
from PIL import Image

from mediary.library.enums import Status
from mediary.tierlists.placement import move, remove
from mediary.tierlists.render import ExportList, ExportRow, encode_png, plan_layout, render
from mediary.tierlists.scope import CandidateFacts, TierScope, in_scope
from mediary.tierlists.settings import ExportSettings, load_tierlist_settings

A, B, C, D = (uuid.UUID(int=n) for n in range(1, 5))
S_TIER, A_TIER = uuid.UUID(int=100), uuid.UUID(int=101)


def test_move_inserts_and_closes_the_gap() -> None:
    layout = {S_TIER: [A, B], A_TIER: [C]}
    assert move(layout, D, A_TIER, 0) == {S_TIER: [A, B], A_TIER: [D, C]}
    assert move(layout, A, A_TIER, 1) == {S_TIER: [B], A_TIER: [C, A]}
    assert move(layout, B, S_TIER, 0) == {S_TIER: [B, A], A_TIER: [C]}
    # positions are clamped
    assert move(layout, C, S_TIER, 99) == {S_TIER: [A, B, C], A_TIER: []}
    assert move(layout, C, S_TIER, -3) == {S_TIER: [C, A, B], A_TIER: []}
    assert remove(layout, B) == {S_TIER: [A], A_TIER: [C]}
    assert layout == {S_TIER: [A, B], A_TIER: [C]}  # the input is untouched


def test_move_on_a_ranking() -> None:
    assert move({None: [A, B, C]}, C, None, 0) == {None: [C, A, B]}
    assert move({}, A, None, 5) == {None: [A]}


def test_scope_filter() -> None:
    period = uuid.uuid4()
    facts = CandidateFacts(Status.FINISHED, frozenset({period}), 2019)
    assert in_scope(facts, TierScope())
    assert in_scope(facts, TierScope(statuses=(Status.FINISHED, Status.DROPPED)))
    assert not in_scope(facts, TierScope(statuses=(Status.BACKLOG,)))
    assert in_scope(facts, TierScope(period_id=period))
    assert not in_scope(facts, TierScope(period_id=uuid.uuid4()))
    assert in_scope(facts, TierScope(release_year_from=2019, release_year_to=2019))
    assert not in_scope(facts, TierScope(release_year_from=2020))
    assert not in_scope(facts, TierScope(release_year_to=2018))
    unknown_year = CandidateFacts(Status.FINISHED, frozenset(), None)
    assert in_scope(unknown_year, TierScope())
    assert not in_scope(unknown_year, TierScope(release_year_to=2030))
    with pytest.raises(ValueError, match="after"):
        TierScope(release_year_from=2021, release_year_to=2020)


SETTINGS = ExportSettings(
    width=1200,
    label_width=160,
    gap=4,
    header_height=64,
    background="#000000",
    header_colour="#ffffff",
    font_path="",
    header_size=32,
    label_size=40,
    rank_size=22,
)
TILE = (240, 180)  # the game `tile` size


def _tiles(count: int, colour: tuple[int, int, int]) -> tuple[Image.Image, ...]:
    return tuple(Image.new("RGB", TILE, colour) for _ in range(count))


def test_tier_list_layout_and_png() -> None:
    export = ExportList(
        title="Best games",
        ranked=False,
        tile_size=TILE,
        rows=(
            ExportRow("S", "#ff7f7f", _tiles(5, (0, 200, 0))),  # 4 per line → 2 lines
            ExportRow("A", "#ffbf7f", ()),  # an empty tier keeps one line
            ExportRow("B", "#ffdf7f", _tiles(2, (0, 0, 200))),
        ),
    )
    plan = plan_layout(export, SETTINGS)
    # header 64 + S (2 x 180 + 3 x 4) + gap + A (180 + 8) + gap + B (180 + 8)
    assert plan.size == (1200, 64 + 372 + 4 + 188 + 4 + 188)
    assert len(plan.tiles) == 7
    assert [label.label for label in plan.labels] == ["S", "A", "B"]
    assert plan.tiles[0] == (164, 68, 404, 248)
    assert plan.tiles[4] == (164, 252, 404, 432)  # the 5th S tile wraps to a second line
    assert plan.labels[1].box == (0, 440, 160, 628)

    png = encode_png(render(export, SETTINGS))
    with Image.open(io.BytesIO(png)) as image:
        assert image.format == "PNG"
        assert image.size == plan.size
        rgb = image.convert("RGB")
        centres = [((b[0] + b[2]) // 2, (b[1] + b[3]) // 2) for b in plan.tiles]
        assert [rgb.getpixel(c) for c in centres] == [(0, 200, 0)] * 5 + [(0, 0, 200)] * 2
        assert rgb.getpixel((5, 445)) == (255, 191, 127)  # the A label's colour


def test_ranking_layout_has_no_label_column() -> None:
    export = ExportList(
        "Top", ranked=True, tile_size=TILE, rows=(ExportRow(None, None, _tiles(6, (9, 9, 9))),)
    )
    plan = plan_layout(export, SETTINGS)
    assert plan.labels == ()
    assert len(plan.tiles) == 6
    assert plan.tiles[0][0] == 4
    # (1200 - 4) // 244 = 4 per line → 2 lines
    assert plan.size == (1200, 64 + 2 * 180 + 3 * 4)
    image = render(export, SETTINGS)
    assert image.size == plan.size


def test_default_settings_load() -> None:
    settings = load_tierlist_settings()
    assert [tier.label for tier in settings.default_tiers] == ["S", "A", "B", "C", "D", "F"]
    assert settings.export.width > settings.export.label_width
