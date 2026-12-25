"""Settings: built-in defaults overlaid with the untracked data/config.local.toml."""

import os
import tomllib
from importlib import resources
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

REPO_ROOT = Path(__file__).resolve().parents[4]
DATA_DIR_ENV = "MEDIARY_DATA_DIR"
LOCAL_CONFIG_NAME = "config.local.toml"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ServerSettings(_Frozen):
    host: str
    port: int
    # Extra Host names the server answers (the `<pc>.<tailnet>.ts.net` name); requests through
    # them must carry `Tailscale-User-Login` equal to `tailscale_login` (ADR-0007).
    allowed_hosts: tuple[str, ...] = ()
    tailscale_login: str = ""
    # A non-loopback `host` is refused unless this is true (plain HTTP, no authentication).
    allow_lan: bool = False


class ImportSettings(_Frozen):
    # Folders an import path sent to the API must sit under: `~` = home, `{data_dir}` = the
    # data folder, relative = under the repository. The CLI takes any path.
    roots: tuple[str, ...]


class BackupSettings(_Frozen):
    keep: int = Field(ge=1)


class ExportSettings(_Frozen):
    keep: int = Field(ge=1)


class PickPartySettings(_Frozen):
    """PICK PARTY guest listener (stage 43, ADR-0013)."""

    # The local port of the guest listener; Tailscale Funnel publishes it on :8443.
    guest_port: int = Field(default=8766, ge=1, le=65535)
    # The public address guests use, e.g. "https://<pc>.<tailnet>.ts.net:8443"; empty = only
    # this PC (http://127.0.0.1:<guest_port>). The guest listener answers only its host name.
    public_url: str = ""
    # A party is forgotten this long after it started, whatever happens in it (K.37).
    lifetime_minutes: float = Field(default=15, gt=0)


class ApiKeys(_Frozen):
    rawg: str
    tmdb: str
    steam: str
    discogs: str
    steam_grid_db: str = ""  # SteamGridDB (game box art, stage 46)


class Accounts(_Frozen):
    """The user's own account IDs at SOURCES (not secrets, but personal: never in the repo)."""

    steam_id: str  # SteamID64 (17 digits), for the Steam owned-games import


class Settings(_Frozen):
    server: ServerSettings
    backups: BackupSettings
    exports: ExportSettings
    imports: ImportSettings
    keys: ApiKeys
    accounts: Accounts
    pick_party: PickPartySettings = PickPartySettings()
    data_dir: Path
    frontend_dist: Path


def default_data_dir() -> Path:
    override = os.environ.get(DATA_DIR_ENV)
    return Path(override) if override else REPO_ROOT / "data"


def merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively overlay `override` on `base` without mutating either."""
    result = dict(base)
    for key, value in override.items():
        current = result.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            result[key] = merge(current, value)
        else:
            result[key] = value
    return result


def _read_defaults() -> dict[str, Any]:
    text = resources.files("mediary.config").joinpath("defaults.toml").read_text("utf-8")
    return tomllib.loads(text)


def load_settings(data_dir: Path | None = None) -> Settings:
    data_dir = data_dir or default_data_dir()
    values = _read_defaults()
    local_file = data_dir / LOCAL_CONFIG_NAME
    if local_file.is_file():
        with local_file.open("rb") as handle:
            values = merge(values, tomllib.load(handle))
    return Settings(
        **values,
        data_dir=data_dir,
        frontend_dist=REPO_ROOT / "frontend" / "dist",
    )
