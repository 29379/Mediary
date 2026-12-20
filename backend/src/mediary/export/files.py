"""Timestamped files in one folder (backups, exports): naming, listing, safe lookup."""

import builtins
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

# What `FileKind.new_path` puts between the prefix and the suffix.
_STAMP = re.compile(r"\d{8}-\d{6}(-\d+)?")


@dataclass(frozen=True)
class StoredFile:
    name: str
    size: int
    created_at: datetime  # naive UTC, from the file's modification time


@dataclass(frozen=True)
class FileKind:
    """Files named `<prefix><yyyymmdd-hhmmss>[-n]<suffix>`; the name sorts by time."""

    prefix: str
    suffix: str

    def matches(self, path: Path) -> bool:
        return (
            path.is_file() and path.name.startswith(self.prefix) and path.name.endswith(self.suffix)
        )

    def new_path(self, folder: Path, now: datetime) -> Path:
        """A free name for `now`; a second file in the same second gets `-2`, `-3`, …"""
        stem = f"{self.prefix}{now:%Y%m%d-%H%M%S}"
        path = folder / f"{stem}{self.suffix}"
        counter = 2
        while path.exists():
            path = folder / f"{stem}-{counter}{self.suffix}"
            counter += 1
        return path

    def paths(self, folder: Path) -> list[Path]:
        """Matching files, oldest first."""
        if not folder.is_dir():
            return []
        found = [path for path in folder.iterdir() if self.matches(path)]
        return sorted(found, key=lambda path: path.name.removesuffix(self.suffix))

    def list(self, folder: Path) -> list[StoredFile]:
        """Matching files, newest first."""
        return [describe(path) for path in reversed(self.paths(folder))]

    def prune(self, folder: Path, keep: int) -> builtins.list[str]:
        """Delete all but the newest `keep` files; returns the deleted names. Only names made by
        `new_path` count, so the prefix `tierlist-a-` never touches `tierlist-a-b-…` files."""
        stamped = [
            path
            for path in self.paths(folder)
            if _STAMP.fullmatch(path.name.removeprefix(self.prefix).removesuffix(self.suffix))
        ]
        old = stamped[:-keep] if keep > 0 else stamped
        for path in old:
            path.unlink()
        return [path.name for path in old]

    def find(self, folder: Path, name: str) -> Path | None:
        """The file called `name`, only if it is one of this kind's files (no path tricks)."""
        return next((path for path in self.paths(folder) if path.name == name), None)


def describe(path: Path) -> StoredFile:
    stat = path.stat()
    created = datetime.fromtimestamp(stat.st_mtime, UTC).replace(tzinfo=None)
    return StoredFile(name=path.name, size=stat.st_size, created_at=created)
