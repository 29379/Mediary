"""Import-path policy: a path sent to the API is accepted only under a configured import root.

Network (UNC, `\\\\host\\share`) and device (`\\\\?\\`, `\\\\.\\`) paths are refused from the
text alone, before any filesystem call, so a request can't make Windows contact another machine
(and send the account's NTLM hash). The CLI is the owner at the keyboard and takes any path.
"""

from collections.abc import Iterator, Sequence
from pathlib import Path

from mediary.config import Settings
from mediary.config.settings import REPO_ROOT
from mediary.security.settings import load_security_settings

DATA_DIR_PLACEHOLDER = "{data_dir}"


class ImportPathError(ValueError):
    """The path is not one an import may read."""


def import_roots(settings: Settings) -> list[Path]:
    """`[imports] roots` as absolute paths: `~` is the user's home, `{data_dir}` the data
    folder, and a relative root sits under the repository."""
    roots: list[Path] = []
    for raw in settings.imports.roots:
        text = raw.replace(DATA_DIR_PLACEHOLDER, str(settings.data_dir))
        path = Path(text).expanduser()
        roots.append((path if path.is_absolute() else REPO_ROOT / path).resolve())
    return roots


def _is_network_or_device(text: str) -> bool:
    return text.replace("/", "\\").startswith("\\\\")


def checked_import_path(raw: str, roots: Sequence[Path]) -> Path:
    """The resolved path, if it lies under one of `roots`. Raises `ImportPathError` naming the
    roots otherwise. Does not check that the path exists."""
    named = ", ".join(str(root) for root in roots) or "none configured"
    text = raw.strip()
    network = f"network and device paths are not accepted; use a folder under: {named}"
    if not text or "\x00" in text or _is_network_or_device(text):
        raise ImportPathError(network)
    path = Path(text).absolute()  # no filesystem call yet
    if _is_network_or_device(str(path)):
        raise ImportPathError(network)
    resolved = path.resolve()
    if _is_network_or_device(str(resolved)) or not any(
        resolved == root or resolved.is_relative_to(root) for root in roots
    ):
        raise ImportPathError(f"{text} is outside the import folders: {named}")
    return resolved


def walk_files(folder: Path, pattern: str) -> Iterator[Path]:
    """Files under `folder` whose name matches `pattern` (a glob), at most `max_walk_depth`
    folders deep and `max_walk_files` files looked at. Links to folders are not followed."""
    limits = load_security_settings().files
    seen = 0
    pending: list[tuple[Path, int]] = [(folder, 0)]
    while pending:
        current, depth = pending.pop(0)
        for child in sorted(current.iterdir()):
            if child.is_dir() and not child.is_symlink():
                if depth + 1 <= limits.max_walk_depth:
                    pending.append((child, depth + 1))
                continue
            seen += 1
            if seen > limits.max_walk_files:
                return
            if child.is_file() and child.match(pattern):
                yield child
