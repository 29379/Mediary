"""Reading a friend's FRIENDS FILE: hostile input (stage 41, `modules/security.md`).

In order: a size cap on the file, a streamed decompression cap (a gzip bomb stops at
`max_json_bytes`), a nesting-depth scan before `json.loads`, the format migrations, the strict
model (unknown fields refused, strings / counts capped, UUIDs and dates parsed), then no time
may lie in the future. Any failure is a `FriendsFileError`; nothing has touched the database.
"""

import json
import zlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import ValidationError

from mediary.friends.format import FriendsFile
from mediary.friends.migrate import UnknownVersionError, migrate
from mediary.friends.settings import FileSettings, load_friends_settings

CHUNK = 1 << 16


class FriendsFileError(ValueError):
    """The file can't be imported; the message says why (shown to the user)."""


def decompress_capped(raw: bytes, cap: int) -> bytes:
    """Gunzip `raw` in chunks, refusing more than `cap` bytes of output."""
    decompressor = zlib.decompressobj(wbits=16 + zlib.MAX_WBITS)
    out = bytearray()
    data = raw
    while not decompressor.eof:
        chunk = decompressor.decompress(data, CHUNK)
        out += chunk
        if len(out) > cap:
            raise FriendsFileError(f"the file unpacks to more than {cap} bytes")
        data = decompressor.unconsumed_tail
        if not chunk and not data:
            break
    if not decompressor.eof:
        raise FriendsFileError("the file is not a complete gzip file")
    return bytes(out)


def json_depth(text: str) -> int:
    """The deepest nesting of arrays / objects, ignoring brackets inside strings."""
    depth = deepest = 0
    in_string = escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "[{":
            depth += 1
            deepest = max(deepest, depth)
        elif char in "]}":
            depth -= 1
    return deepest


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _times(content: FriendsFile) -> list[datetime]:
    sections = (
        content.works,
        content.entries,
        content.sessions,
        content.copies,
        content.want_lines,
        content.all_time,
        content.period_favourites,
    )
    times = [content.exported_at]
    times += [row.updated_at for rows in sections for row in rows]
    times += [t.deleted_at for t in content.tombstones]
    return times


def _naive(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


def parse_friends_bytes(
    raw: bytes, settings: FileSettings | None = None, now: datetime | None = None
) -> FriendsFile:
    limits = settings or load_friends_settings().file
    if len(raw) > limits.max_file_bytes:
        raise FriendsFileError(f"the file is larger than {limits.max_file_bytes} bytes")
    try:
        text = decompress_capped(raw, limits.max_json_bytes).decode("utf-8")
    except (zlib.error, OSError, EOFError, UnicodeDecodeError) as error:
        raise FriendsFileError(f"not a Mediary friends file ({type(error).__name__})") from None
    if json_depth(text) > limits.max_depth:
        raise FriendsFileError("the file is nested too deeply")
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as error:
        raise FriendsFileError(f"the file is not valid JSON ({error})") from None
    if not isinstance(data, dict):
        raise FriendsFileError("the file is not a Mediary friends file")
    try:
        content = FriendsFile.model_validate(migrate(data))
    except UnknownVersionError as error:
        raise FriendsFileError(str(error)) from None
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise FriendsFileError(
            f"the file doesn't match the format ({error.error_count()} problems; first: "
            f"{where}: {first['msg']})"
        ) from None
    latest = (now or _now()) + timedelta(minutes=limits.future_skew_minutes)
    if any(_naive(t) > latest for t in _times(content)):
        raise FriendsFileError("the file has times in the future; refused")
    return content


def read_friends_file(path: Path, settings: FileSettings | None = None) -> FriendsFile:
    limits = settings or load_friends_settings().file
    if path.stat().st_size > limits.max_file_bytes:
        raise FriendsFileError(f"{path.name} is larger than {limits.max_file_bytes} bytes")
    return parse_friends_bytes(path.read_bytes(), limits)
