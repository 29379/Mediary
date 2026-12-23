"""Import paths: only under the import roots; network and device paths refused by text."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mediary.config import Settings, load_settings
from mediary.config.settings import REPO_ROOT
from mediary.security import paths
from mediary.security.paths import ImportPathError, checked_import_path, import_roots, walk_files


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "exports"
    folder.mkdir()
    (folder / "export.csv").write_text("x", encoding="utf-8")
    return folder


@pytest.mark.parametrize(
    "raw",
    [
        r"\\attacker\share\x.xlsx",
        "//attacker/share/x.xlsx",
        r"\\?\C:\Windows\win.ini",
        r"\\.\pipe\x",
        "",
        "   ",
        "a\x00b",
    ],
)
def test_network_and_device_paths_are_refused_before_any_filesystem_call(
    raw: str, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_filesystem(*_: object) -> None:
        raise AssertionError("the filesystem was asked")

    monkeypatch.setattr(Path, "resolve", no_filesystem)
    monkeypatch.setattr(Path, "exists", no_filesystem)

    with pytest.raises(ImportPathError, match="network and device paths"):
        checked_import_path(raw, [root])


def test_inside_and_outside_the_roots(root: Path, tmp_path: Path) -> None:
    inside = checked_import_path(str(root / "export.csv"), [root])
    assert inside == (root / "export.csv").resolve()
    assert checked_import_path(str(root), [root]) == root.resolve()
    assert checked_import_path(str(root / "missing.zip"), [root]).name == "missing.zip"

    with pytest.raises(ImportPathError, match="outside the import folders") as error:
        checked_import_path(str(tmp_path / "elsewhere.csv"), [root])
    assert str(root) in str(error.value)
    with pytest.raises(ImportPathError, match="outside"):
        checked_import_path(str(root / ".." / "elsewhere.csv"), [root])
    with pytest.raises(ImportPathError, match="none configured"):
        checked_import_path(str(root / "export.csv"), [])


def test_roots_expand_home_data_dir_and_the_repository(settings: Settings) -> None:
    imports = settings.imports.model_copy(
        update={"roots": ("local_files", "{data_dir}/imports", "~/Downloads")}
    )
    roots = import_roots(settings.model_copy(update={"imports": imports}))

    assert roots == [
        (REPO_ROOT / "local_files").resolve(),
        (settings.data_dir / "imports").resolve(),
        (Path.home() / "Downloads").resolve(),
    ]


def test_the_default_roots_cover_the_import_page_defaults(tmp_path: Path) -> None:
    roots = import_roots(load_settings(tmp_path / "data"))  # built-in defaults only
    page_default = REPO_ROOT / "local_files" / "exports" / "letterboxd.zip"
    spreadsheet = REPO_ROOT / "local_files" / "Gaming backlog.xlsx"

    assert checked_import_path(str(page_default), roots) == page_default.resolve()
    assert checked_import_path(str(spreadsheet), roots) == spreadsheet.resolve()
    assert checked_import_path(str(tmp_path / "data" / "imports" / "x.csv"), roots)


def test_folder_walks_stop_at_the_depth_limit(tmp_path: Path) -> None:
    deep = tmp_path
    for level in range(8):
        deep = deep / f"d{level}"
        deep.mkdir()
        (deep / f"level{level}.csv").write_text("x", encoding="utf-8")

    found = sorted(path.name for path in walk_files(tmp_path, "*.csv"))

    limit = paths.load_security_settings().files.max_walk_depth
    assert found == [f"level{level}.csv" for level in range(limit)]


@pytest.mark.parametrize(
    ("route", "extra"),
    [
        ("/api/imports/spreadsheet", {}),
        ("/api/imports/side-dataset", {}),
        ("/api/imports/saved-pages", {"site": "hltb"}),
        ("/api/imports/letterboxd", {}),
        ("/api/imports/filmweb", {}),
        ("/api/imports/rym", {}),
        ("/api/imports/csv", {"file_id": "x"}),
    ],
)
def test_every_import_route_refuses_unc_and_outside_paths_naming_the_roots(
    app_client: TestClient, settings: Settings, route: str, extra: dict[str, str]
) -> None:
    unc = app_client.post(route, json={"path": r"\\attacker\share\x", **extra})
    outside = app_client.post(route, json={"path": str(REPO_ROOT / "README.md"), **extra})

    assert (unc.status_code, outside.status_code) == (422, 422)
    for response in (unc, outside):
        assert str(settings.data_dir.parent) in response.json()["detail"]
