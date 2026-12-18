"""SIDE DATASET PARAMETERS (stored as JSON on the dataset) and their defaults."""

import tomllib
from functools import cache
from importlib import resources

from pydantic import BaseModel, ConfigDict, Field, PositiveInt


class DatasetParameters(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    min_valid_rating: int
    small_sample_n: PositiveInt
    window_half_width: float = Field(gt=0, le=1)
    min_items_per_window: PositiveInt
    moving_average_half_window: int = Field(ge=0)


class SideDatasetDefaults(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rating_scale: tuple[int, int]
    parameters: DatasetParameters


@cache
def load_defaults() -> SideDatasetDefaults:
    text = (
        resources.files("mediary.side_datasets")
        .joinpath("defaults/side_datasets.toml")
        .read_text("utf-8")
    )
    return SideDatasetDefaults.model_validate(tomllib.loads(text))
