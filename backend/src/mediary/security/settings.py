"""Security settings loaded from defaults/security.toml (data, not code)."""

import re
import tomllib
from functools import cache
from importlib import resources

from pydantic import BaseModel, ConfigDict, PositiveInt


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RequestSettings(_Frozen):
    loopback_hosts: tuple[str, ...]
    unsafe_methods: tuple[str, ...]


class FileLimits(_Frozen):
    max_file_bytes: PositiveInt
    max_zip_members: PositiveInt
    max_zip_member_bytes: PositiveInt
    max_zip_total_bytes: PositiveInt
    max_csv_field_bytes: PositiveInt
    max_walk_depth: PositiveInt
    max_walk_files: PositiveInt


class SecuritySettings(_Frozen):
    request: RequestSettings
    files: FileLimits
    external_ids: dict[str, str]

    def id_pattern(self, source: str) -> re.Pattern[str]:
        return _compiled(self.external_ids.get(source) or self.external_ids["default"])


@cache
def _compiled(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern)


@cache
def load_security_settings() -> SecuritySettings:
    text = resources.files("mediary.security").joinpath("defaults/security.toml").read_text("utf-8")
    settings = SecuritySettings.model_validate(tomllib.loads(text))
    if "default" not in settings.external_ids:
        raise ValueError("security.toml [external_ids] needs a `default` pattern")
    return settings
