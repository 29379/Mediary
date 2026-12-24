"""FRIENDS caps and comparison sizes, loaded from defaults/friends.toml."""

import tomllib
from functools import cache
from importlib import resources

from pydantic import BaseModel, ConfigDict, PositiveInt


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class FileSettings(_Frozen):
    max_file_bytes: PositiveInt
    max_json_bytes: PositiveInt
    max_depth: PositiveInt
    future_skew_minutes: PositiveInt


class CoverSettings(_Frozen):
    max_fetches_per_import: PositiveInt


class ExportSettings(_Frozen):
    # Logged deletions older than this many days are deleted at each export (K.32): a friend
    # who imports no file for longer keeps the WORKS deleted in that time.
    tombstone_days: PositiveInt


class ComparisonSettings(_Frozen):
    min_shared_rated: PositiveInt
    top_disagreements: PositiveInt
    max_picks: PositiveInt


class FriendsSettings(_Frozen):
    file: FileSettings
    covers: CoverSettings
    export: ExportSettings
    comparison: ComparisonSettings


@cache
def load_friends_settings() -> FriendsSettings:
    text = resources.files("mediary.friends").joinpath("defaults/friends.toml").read_text("utf-8")
    return FriendsSettings.model_validate(tomllib.loads(text))
