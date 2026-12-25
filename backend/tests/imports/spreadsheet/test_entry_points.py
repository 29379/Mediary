"""The CLI command and the job API around the spreadsheet importer."""

import io
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session, sessionmaker

from mediary.cli import main
from mediary.config import Settings


def test_api_runs_a_job_returning_the_report(
    app_client: TestClient, make_xlsx: Any, row: Any
) -> None:
    path = make_xlsx({"2026": [row("Celeste"), row("Tunic")]})

    response = app_client.post(
        "/api/imports/spreadsheet", json={"path": str(path), "dry_run": True}
    )
    assert response.status_code == 202
    app_client.app.state.jobs.wait_idle()

    job = app_client.get(f"/api/jobs/{response.json()['job_id']}").json()
    assert job["status"] == "succeeded"
    assert job["kind"] == "import:spreadsheet"
    assert job["result"]["dry_run"] is True
    assert job["result"]["created"] == 2
    assert job["result"]["counts"]["rows 2026"] == 2


def test_api_rejects_a_missing_file(app_client: TestClient, tmp_path: Path) -> None:
    response = app_client.post(
        "/api/imports/spreadsheet", json={"path": str(tmp_path / "nope.xlsx")}
    )
    assert response.status_code == 422


def test_cli_dry_run_prints_the_report(
    settings: Settings,
    sessions: sessionmaker[Session],
    make_xlsx: Any,
    row: Any,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("MEDIARY_DATA_DIR", str(settings.data_dir))
    rows = [row(f"Game {i}", finished=True, favourite="❤️") for i in range(11)]
    path = make_xlsx({"2025": rows})

    main(["import", "spreadsheet", str(path), "--dry-run"])

    out = capsys.readouterr().out
    assert out.startswith("dry run: spreadsheet: read 11, created 11")
    assert "rows 2025: 11" in out
    assert "OVER CAP: ❤️ 2025 game has 11 (cap 3)" in out  # 11 played: ceil(11 / 4)


def test_cli_refuses_an_unmigrated_database(
    tmp_path: Path, make_xlsx: Any, row: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MEDIARY_DATA_DIR", str(tmp_path / "empty"))
    with pytest.raises(SystemExit, match="not migrated"):
        main(["import", "spreadsheet", str(make_xlsx({"2026": [row("Celeste")]}))])


def test_api_imports_covers_when_asked(
    app_client: TestClient, make_xlsx: Any, row: Any, settings: Settings
) -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (960, 720), "red").save(buffer, format="PNG")
    path = make_xlsx({"2026": [row("Celeste")]}, images={"2026": [(2, buffer.getvalue())]})

    response = app_client.post("/api/imports/spreadsheet", json={"path": str(path), "covers": True})
    app_client.app.state.jobs.wait_idle()

    job = app_client.get(f"/api/jobs/{response.json()['job_id']}").json()
    assert job["result"]["counts"]["covers added"] == 1
    assert len(list((settings.data_dir / "covers" / "thumb").iterdir())) == 1
