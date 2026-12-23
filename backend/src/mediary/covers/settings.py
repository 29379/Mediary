"""Cover settings loaded from defaults/covers.toml."""

import tomllib
from functools import cache
from importlib import resources

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from mediary.library.enums import Medium

type Rgb = tuple[int, int, int]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class StorageSettings(_Frozen):
    webp_quality: int = Field(ge=0, le=100)
    alpha_background: Rgb
    formats: tuple[str, ...]
    max_pixels: PositiveInt
    padding_blur: float = Field(default=0.04, ge=0, le=1)
    padding_brightness: float = Field(default=0.55, ge=0, le=1)


class AutocropSettings(_Frozen):
    ratio_tolerance: float = Field(ge=0)
    analysis_max_side: PositiveInt
    face_cascade: str
    face_scale_factor: float = Field(gt=1)
    face_min_neighbors: PositiveInt
    face_min_size: float = Field(gt=0, le=1)
    face_weight: float = Field(ge=0)
    min_saliency_range: float = Field(ge=0, le=1)
    min_saliency_confidence: float = Field(ge=0, le=1)
    entropy_steps: int = Field(ge=2)
    check_below_confidence: float = Field(ge=0, le=1)
    check_above_ratio_change: float = Field(ge=0, le=1)


class TitleTileSettings(_Frozen):
    saturation: float = Field(ge=0, le=1)
    lightness: float = Field(ge=0, le=1)
    font_path: str
    font_fallbacks: tuple[str, ...] = ()
    title_size: PositiveFloat
    margin: float = Field(ge=0, lt=0.5)


class PipelineSettings(_Frozen):
    sources: dict[Medium, tuple[str, ...]]
    check_kinds: tuple[str, ...] = ()
    max_image_bytes: PositiveInt
    manual_ratio_tolerance: float = Field(ge=0, lt=1)
    manual_max_zoom_out: float = Field(default=3.0, ge=1)
    image_hosts: dict[str, tuple[str, ...]]


class CoverSettings(_Frozen):
    storage: StorageSettings
    autocrop: AutocropSettings
    title_tile: TitleTileSettings
    pipeline: PipelineSettings


@cache
def load_cover_settings() -> CoverSettings:
    text = resources.files("mediary.covers").joinpath("defaults/covers.toml").read_text("utf-8")
    return CoverSettings.model_validate(tomllib.loads(text))
