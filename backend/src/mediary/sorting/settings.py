"""Default SORT POLICIES and score settings, loaded from defaults/policies.toml."""

import tomllib
from functools import cache
from importlib import resources
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from mediary.library.enums import Medium
from mediary.sorting.policy import SortPolicyConfig

ALL_SCOPE: Literal["all"] = "all"
# Where a default policy applies: the mixed view ("all") or one MEDIUM.
type PolicyScope = Literal["all"] | Medium


class ScoreSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    unknown_priority: int = Field(ge=1, le=10)


class DefaultPolicy(SortPolicyConfig):
    """A seeded policy: its config plus a name and the scopes it is the default for."""

    name: str = Field(min_length=1)
    default_for: tuple[PolicyScope, ...] = ()

    def config(self) -> SortPolicyConfig:
        return SortPolicyConfig(
            groups=self.groups,
            sort=self.sort,
            weights=self.weights,
            medium_weights=self.medium_weights,
            quality_share=self.quality_share,
        )


class SortDefaults(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    score: ScoreSettings
    policy: tuple[DefaultPolicy, ...]


def scope_of(medium: Medium | None) -> PolicyScope:
    return ALL_SCOPE if medium is None else medium


def parse_sort_defaults(values: dict[str, object]) -> SortDefaults:
    return SortDefaults.model_validate(values)


@cache
def load_sort_defaults() -> SortDefaults:
    text = resources.files("mediary.sorting").joinpath("defaults/policies.toml").read_text("utf-8")
    return parse_sort_defaults(tomllib.loads(text))
