"""FRIENDS FILE format migrations: a chain of pure functions, one per version step.

`migrate(data)` takes the parsed JSON of any known version and returns version-1 data for the
strict `FriendsFile` model. Version 0 is the synthetic pre-release shape the tests use
(`version` instead of `format_version`, `install` instead of `install_id`, no periods); real
files start at version 1 (stage 40).
"""

from collections.abc import Callable
from typing import Any

from mediary.friends.format import FORMAT, FORMAT_VERSION

type Data = dict[str, Any]


class UnknownVersionError(ValueError):
    pass


def _v0_to_v1(data: Data) -> Data:
    out = {k: v for k, v in data.items() if k not in ("version", "install")}
    out["format"] = FORMAT
    out["format_version"] = 1
    out["install_id"] = data.get("install")
    out.setdefault("periods", [])
    return out


STEPS: dict[int, Callable[[Data], Data]] = {0: _v0_to_v1}


def version_of(data: Data) -> int:
    raw = data.get("format_version", data.get("version"))
    if not isinstance(raw, int) or isinstance(raw, bool):
        raise UnknownVersionError("the file has no format version")
    return raw


def migrate(data: Data) -> Data:
    version = version_of(data)
    if version > FORMAT_VERSION:
        raise UnknownVersionError(
            f"the file is format version {version}; this Mediary reads up to {FORMAT_VERSION}"
        )
    while version < FORMAT_VERSION:
        step = STEPS.get(version)
        if step is None:
            raise UnknownVersionError(f"format version {version} is not supported")
        data = step(data)
        version = version_of(data)
    return data
