"""External-ID checks: every ID stored on a WORK must match its SOURCE's pattern (data in
security.toml). A bad ID (e.g. a path or a URL from a spoofed response or a friend's file) is
dropped, never sent to a SOURCE or stored."""

import logging
from collections.abc import Callable, Mapping

from mediary.security.settings import load_security_settings

log = logging.getLogger(__name__)

type Warn = Callable[[str], None]


def is_valid_id(source: str, value: str) -> bool:
    """Whether `value` is a well-formed ID of `source` (a full match of its pattern)."""
    return load_security_settings().id_pattern(source).fullmatch(value) is not None


def valid_ids(ids: Mapping[str, str], warn: Warn | None = None) -> dict[str, str]:
    """`ids` without the malformed ones; each dropped ID is reported through `warn` (logged
    when no `warn` is given)."""
    kept: dict[str, str] = {}
    for source, value in ids.items():
        if is_valid_id(source, value):
            kept[source] = value
        else:
            message = f"dropped a malformed {source} ID: {value[:80]!r}"
            (warn or log.warning)(message)
    return kept


def id_sources() -> list[str]:
    """The SOURCES with their own ID pattern: what the external-ID editor offers."""
    return sorted(name for name in load_security_settings().external_ids if name != "default")
