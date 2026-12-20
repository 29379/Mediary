"""Caps for files an importer reads: a size cap per file, a capped ZIP reader (member count,
member size, total size) and a CSV field-size cap. Today's files are the owner's own exports;
friends' files (stages 40-42) and the generic CSV must go through the same helpers."""

import csv
import io
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO, Any

from mediary.security.settings import FileLimits, load_security_settings


class FileLimitError(ValueError):
    """The file is larger (or has more parts) than an import accepts."""


def _limits(limits: FileLimits | None) -> FileLimits:
    return limits or load_security_settings().files


def check_file_size(path: Path, limits: FileLimits | None = None) -> None:
    cap = _limits(limits).max_file_bytes
    if path.stat().st_size > cap:
        raise FileLimitError(f"{path.name} is larger than {cap} bytes")


def read_capped(path: Path, limits: FileLimits | None = None) -> bytes:
    """The file's bytes, refusing a file over `max_file_bytes`."""
    check_file_size(path, limits)
    return path.read_bytes()


def set_csv_field_limit(limits: FileLimits | None = None) -> None:
    """Cap one CSV cell (Python's default is 128 KiB, too small for a long review)."""
    csv.field_size_limit(_limits(limits).max_csv_field_bytes)


class CappedZip:
    """A read-only ZIP whose member count is checked on open and whose reads stop at the
    per-member and total caps (sizes in the archive's directory can lie, so the bytes read
    are counted, not trusted)."""

    def __init__(self, archive: zipfile.ZipFile, limits: FileLimits) -> None:
        self._archive = archive
        self._limits = limits
        self._total = 0
        if len(archive.infolist()) > limits.max_zip_members:
            raise FileLimitError(f"the archive has more than {limits.max_zip_members} entries")

    def namelist(self) -> list[str]:
        return self._archive.namelist()

    def open(self, name: str) -> IO[bytes]:
        return io.BufferedReader(_CappedStream(self, self._archive.open(name), name))

    def read(self, name: str) -> bytes:
        with self.open(name) as stream:
            return stream.read()

    def _count(self, name: str, member_read: int, more: int) -> None:
        if member_read > self._limits.max_zip_member_bytes:
            raise FileLimitError(f"{name} in the archive is larger than allowed")
        self._total += more
        if self._total > self._limits.max_zip_total_bytes:
            raise FileLimitError("the archive unpacks to more than allowed")


class _CappedStream(io.RawIOBase):
    """Counts the bytes read from one member."""

    def __init__(self, owner: CappedZip, stream: IO[bytes], name: str) -> None:
        self._owner = owner
        self._stream = stream
        self._name = name
        self._read = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        data = self._stream.read(len(buffer))
        self._read += len(data)
        self._owner._count(self._name, self._read, len(data))
        buffer[: len(data)] = data
        return len(data)

    def close(self) -> None:
        self._stream.close()
        super().close()


@contextmanager
def open_zip(path: Path, limits: FileLimits | None = None) -> Iterator[CappedZip]:
    """Open a ZIP for reading with every cap applied (raises `zipfile.BadZipFile` /
    `OSError` as `zipfile.ZipFile` does, `FileLimitError` past a cap)."""
    limits = _limits(limits)
    check_file_size(path, limits)
    with zipfile.ZipFile(path) as archive:
        yield CappedZip(archive, limits)
