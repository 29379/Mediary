"""TIER LIST settings loaded from defaults/tierlists.toml."""

import tomllib
from functools import cache
from importlib import resources
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, PositiveInt

Colour = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class TierDefault(_Frozen):
    label: str = Field(min_length=1)
    colour: Colour


class ExportSettings(_Frozen):
    width: PositiveInt
    label_width: PositiveInt
    gap: NonNegativeInt
    header_height: NonNegativeInt
    background: Colour
    header_colour: Colour
    font_path: str
    font_fallbacks: tuple[str, ...] = ()
    header_size: PositiveInt
    label_size: PositiveInt
    rank_size: PositiveInt


class TierListSettings(_Frozen):
    default_tiers: tuple[TierDefault, ...]
    export: ExportSettings


@cache
def load_tierlist_settings() -> TierListSettings:
    text = (
        resources.files("mediary.tierlists").joinpath("defaults/tierlists.toml").read_text("utf-8")
    )
    return TierListSettings.model_validate(tomllib.loads(text))


def hex_to_rgb(colour: str) -> tuple[int, int, int]:
    value = colour.removeprefix("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)
