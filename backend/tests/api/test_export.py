import io
import json
import zipfile

from fastapi.testclient import TestClient

from mediary.config import Settings


def test_back_up_now_and_list(app_client: TestClient, settings: Settings) -> None:
    response = app_client.post("/api/backups")

    assert response.status_code == 200
    name = response.json()["name"]
    assert (settings.data_dir / "backups" / name).is_file()
    assert [b["name"] for b in app_client.get("/api/backups").json()] == [name]


def test_export_now_list_and_download(app_client: TestClient) -> None:
    created = app_client.post("/api/exports")

    assert created.status_code == 200
    name = created.json()["name"]
    assert [e["name"] for e in app_client.get("/api/exports").json()] == [name]
    download = app_client.get(f"/api/exports/{name}")
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
        assert "sessions" in json.loads(archive.read("mediary.json"))["tables"]


def test_unknown_or_sneaky_export_name_is_404(app_client: TestClient) -> None:
    assert app_client.get("/api/exports/mediary-export-1.zip").status_code == 404
    assert app_client.get("/api/exports/..%2Fmediary.db").status_code == 404
