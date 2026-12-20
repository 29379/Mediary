"""PERIOD buckets and the placement setting, loaded from defaults/periods.toml."""

import tomllib
from datetime import date
from functools import cache
from importlib import resources
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class Bucket(BaseModel):
    """A fixed PERIOD (e.g. Childhood): a name and optional start / end dates."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    start: date | None = None
    end: date | None = None


class Placement(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    older_bucket_share: Annotated[float, Field(gt=0, lt=1)]


class PeriodSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    buckets: tuple[Bucket, ...]
    placement: Placement


@cache
def load_period_settings() -> PeriodSettings:
    text = resources.files("mediary.library").joinpath("defaults/periods.toml").read_text("utf-8")
    return PeriodSettings.model_validate(tomllib.loads(text))
