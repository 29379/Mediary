from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from mediary.cli import main
from mediary.config import Settings
from tests.api.test_entries import add_game
from tests.imports.side_dataset.workbooks import MakeBosses, bosses_factory
from tests.side_datasets.test_images import image_bytes


@pytest.fixture
def make_bosses(tmp_path: Path) -> MakeBosses:
    return bosses_factory(tmp_path)


def _dataset(client: TestClient, **fields: Any) -> dict[str, Any]:
    response = client.post("/api/side-datasets", json={"name": "Bosses", **fields})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _item(client: TestClient, base: str, subject: str, name: str, rating: int = 3) -> str:
    response = client.post(
        f"{base}/subjects/{subject}/items",
        json={"name": name, "category": "Main", "rating": rating},
    )
    assert response.status_code == 201, response.text
    item_id: str = response.json()["id"]
    return item_id


def test_dataset_crud_with_defaults(app_client: TestClient) -> None:
    created = _dataset(app_client)
    assert (created["rating_min"], created["rating_max"], created["zero_unrated"]) == (1, 6, True)
    assert created["visibility"] == "friends"
    assert created["parameters"]["small_sample_n"] == 10
    assert app_client.post("/api/side-datasets", json={"name": "Bosses"}).status_code == 409
    bad_scale = {"name": "X", "rating_min": 5, "rating_max": 2}
    assert app_client.post("/api/side-datasets", json=bad_scale).status_code == 422

    base = f"/api/side-datasets/{created['id']}"
    patched = app_client.patch(base, json={"name": "FS bosses", "visibility": "private"})
    assert (patched.json()["name"], patched.json()["visibility"]) == ("FS bosses", "private")

    params = {**created["parameters"], "small_sample_n": 5}
    assert app_client.put(f"{base}/parameters", json=params).json()["parameters"] == params
    params["window_half_width"] = 0
    assert app_client.put(f"{base}/parameters", json=params).status_code == 422

    dictionary = [
        {"category": "Main", "group": "Main", "source": "Base"},
        {"category": "DLC", "group": "Main", "source": "DLC"},
    ]
    assert app_client.put(f"{base}/dictionary", json=dictionary).json()["dictionary"] == dictionary
    replaced = app_client.put(f"{base}/dictionary", json=dictionary[::-1]).json()
    assert [row["category"] for row in replaced["dictionary"]] == ["DLC", "Main"]
    assert app_client.put(f"{base}/dictionary", json=dictionary * 2).status_code == 409

    [summary] = app_client.get("/api/side-datasets").json()
    assert (summary["subjects"], summary["items"]) == (0, 0)
    assert app_client.delete(base).status_code == 204
    assert app_client.get(base).status_code == 404


def test_subjects_items_and_reorder(app_client: TestClient) -> None:
    base = f"/api/side-datasets/{_dataset(app_client)['id']}"
    entry = add_game(app_client, "Elden Ring")
    subject = app_client.post(
        f"{base}/subjects", json={"label": "Elden Ring", "short_label": "ER"}
    ).json()
    assert subject["position"] == 0
    other = app_client.post(f"{base}/subjects", json={"label": "Sekiro"}).json()
    assert other["short_label"] == "Sekiro"
    assert app_client.post(f"{base}/subjects", json={"label": "Sekiro"}).status_code == 409

    linked = app_client.patch(f"{base}/subjects/{subject['id']}", json={"entry_id": entry["id"]})
    assert linked.json()["entry_id"] == entry["id"]
    unknown = app_client.patch(
        f"{base}/subjects/{subject['id']}",
        json={"entry_id": "00000000-0000-0000-0000-000000000000"},
    )
    assert unknown.status_code == 422

    sid = subject["id"]
    a, b, c = (_item(app_client, base, sid, name) for name in ("A", "B", "C"))
    _item(app_client, base, other["id"], "Genichiro", rating=0)  # 0 = not rated
    off_scale = {"name": "D", "category": "Main", "rating": 7}
    assert app_client.post(f"{base}/subjects/{sid}/items", json=off_scale).status_code == 422
    duplicate = {"name": "A", "category": "Main"}
    assert app_client.post(f"{base}/subjects/{sid}/items", json=duplicate).status_code == 409

    reordered = app_client.put(f"{base}/subjects/{sid}/order", json={"item_ids": [c, a, b]})
    assert [(i["name"], i["play_order"]) for i in reordered.json()] == [
        ("C", 0),
        ("A", 1),
        ("B", 2),
    ]
    incomplete = app_client.put(f"{base}/subjects/{sid}/order", json={"item_ids": [c, a]})
    assert incomplete.status_code == 422

    edited = app_client.patch(
        f"{base}/items/{a}", json={"rating": 6, "note": "great", "category": "DLC"}
    ).json()
    assert (edited["rating"], edited["note"], edited["category"]) == (6, "great", "DLC")
    cleared = app_client.patch(f"{base}/items/{a}", json={"clear": ["note"]}).json()
    assert cleared["note"] is None

    assert app_client.delete(f"{base}/items/{c}").status_code == 204
    items = app_client.get(f"{base}/items", params={"subject": sid}).json()
    assert [(i["name"], i["play_order"]) for i in items] == [("A", 0), ("B", 1)]
    every = app_client.get(f"{base}/items").json()
    assert [i["name"] for i in every] == ["A", "B", "Genichiro"]

    detail = app_client.get(base).json()
    assert [(s["label"], s["items"]) for s in detail["subjects"]] == [
        ("Elden Ring", 2),
        ("Sekiro", 1),
    ]

    order = {"subject_ids": [other["id"], sid]}
    moved = app_client.put(f"{base}/subjects/order", json=order)
    assert [(s["label"], s["position"]) for s in moved.json()] == [("Sekiro", 0), ("Elden Ring", 1)]
    assert [s["label"] for s in app_client.get(base).json()["subjects"]] == ["Sekiro", "Elden Ring"]
    assert [i["name"] for i in app_client.get(f"{base}/items").json()] == ["Genichiro", "A", "B"]
    missing = app_client.put(f"{base}/subjects/order", json={"subject_ids": [sid]})
    assert missing.status_code == 422
    twice = app_client.put(f"{base}/subjects/order", json={"subject_ids": [sid, sid]})
    assert twice.status_code == 422
    app_client.put(f"{base}/subjects/order", json={"subject_ids": [sid, other["id"]]})
    assert app_client.delete(f"{base}/subjects/{sid}").status_code == 204
    after = app_client.get(base).json()["subjects"]
    assert [(s["label"], s["position"]) for s in after] == [("Sekiro", 0)]
    assert app_client.get(f"{base}/items").json()[0]["name"] == "Genichiro"


def test_item_image_upload_replace_and_remove(app_client: TestClient, settings: Settings) -> None:
    base = f"/api/side-datasets/{_dataset(app_client)['id']}"
    sid = app_client.post(f"{base}/subjects", json={"label": "Elden Ring"}).json()["id"]
    item = _item(app_client, base, sid, "Malenia")
    assert app_client.get(f"{base}/items").json()[0]["image_url"] is None
    folder = settings.data_dir / "side_datasets" / "images"

    red = image_bytes(colour="red")
    uploaded = app_client.post(
        f"{base}/items/{item}/image", content=red, headers={"Content-Type": "image/png"}
    )
    assert uploaded.status_code == 200, uploaded.text
    first = uploaded.json()
    assert first["image_path"].startswith("upload:")
    served = app_client.get(first["image_url"])
    assert (served.status_code, served.content) == (200, red)
    assert served.headers["content-type"] == "image/png"
    assert "immutable" in served.headers["cache-control"]

    png = {"Content-Type": "image/png"}
    refused = app_client.post(f"{base}/items/{item}/image", content=b"not an image", headers=png)
    assert refused.status_code == 422
    untyped = app_client.post(f"{base}/items/{item}/image", content=image_bytes(colour="blue"))
    assert untyped.status_code == 415
    assert app_client.get(f"{base}/items").json()[0]["image_path"] == first["image_path"]

    second = app_client.post(
        f"{base}/items/{item}/image", content=image_bytes(colour="blue"), headers=png
    )
    assert second.json()["image_url"] != first["image_url"]
    assert app_client.get(first["image_url"]).status_code == 404  # the replaced file is gone
    assert len(list(folder.iterdir())) == 1

    removed = app_client.delete(f"{base}/items/{item}/image").json()
    assert (removed["image_path"], removed["image_url"]) == (None, None)
    assert not any(folder.iterdir())
    assert app_client.get("/api/side-datasets/images/..%2Fmediary.db").status_code == 404
    missing = "/api/side-datasets/00000000-0000-0000-0000-000000000000/items"
    assert app_client.post(f"{missing}/{item}/image", content=red, headers=png).status_code == 404


def test_import_job_then_confirm_changes(app_client: TestClient, make_bosses: MakeBosses) -> None:
    def run(path: str) -> dict[str, Any]:
        response = app_client.post("/api/imports/side-dataset", json={"path": path})
        assert response.status_code == 202
        app_client.app.state.jobs.wait_idle()  # type: ignore[attr-defined]
        job = app_client.get(f"/api/jobs/{response.json()['job_id']}").json()
        assert job["status"] == "succeeded", job
        result: dict[str, Any] = job["result"]
        return result

    first = run(str(make_bosses()))
    assert first["first_import"] is True
    assert first["report"]["created"] == 5
    base = f"/api/side-datasets/{first['dataset_id']}"

    changed = [["Game A", None, "First", "Main", 1.0]]
    second = run(str(make_bosses(items=changed)))
    assert [(c["item"], c["field"], c["old"], c["new"]) for c in second["changes"]] == [
        ("First", "rating", 4, 1)
    ]
    applied = app_client.post(f"{base}/import-changes", json={"changes": second["changes"]})
    assert applied.json() == {"applied": 1}
    items = app_client.get(f"{base}/items").json()
    assert next(i for i in items if i["name"] == "First")["rating"] == 1

    missing = app_client.post("/api/imports/side-dataset", json={"path": "nope.xlsx"})
    assert missing.status_code == 422


def test_cli_import_prints_the_report(
    settings: Settings,
    sessions: sessionmaker[Session],
    make_bosses: MakeBosses,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("MEDIARY_DATA_DIR", str(settings.data_dir))

    main(["import", "bosses", str(make_bosses()), "--dry-run"])

    out = capsys.readouterr().out
    assert out.startswith("dry run: side_dataset: read 5, created 5")
    assert "items Game A: 3" in out


def test_stats_and_explorer(app_client: TestClient) -> None:
    base = f"/api/side-datasets/{_dataset(app_client)['id']}"
    dictionary = [{"category": "Main", "group": "Main", "source": "Base"}]
    app_client.put(f"{base}/dictionary", json=dictionary)
    sid = app_client.post(f"{base}/subjects", json={"label": "Elden Ring"}).json()["id"]
    first = _item(app_client, base, sid, "Margit", 4)
    _item(app_client, base, sid, "Godrick", 0)
    _item(app_client, base, sid, "Rennala", 6)

    stats = app_client.get(f"{base}/stats")
    assert stats.status_code == 200, stats.text
    body = stats.json()
    assert body["groups"] == ["Main"] and body["rating_values"] == [1, 2, 3, 4, 5, 6]
    assert [p["perspective"]["key"] for p in body["perspectives"]] == ["group:Main", "all"]
    row = body["perspectives"][1]["rows"][0]
    assert (row["subject_id"], row["stats"]["n"], row["stats"]["mean"]) == (sid, 2, 5)
    assert body["quality"]["unrated_items"] == 1
    assert len(body["progression"][0]["positions"]) == 21

    explorer = app_client.get(f"{base}/explorer", params={"subject": sid})
    assert explorer.status_code == 200, explorer.text
    points = explorer.json()["points"]
    assert (points[0]["item_id"], points[0]["rating"]) == (first, 4)
    assert [p["moving_average"] for p in points] == [5, 5]
    grouped = app_client.get(
        f"{base}/explorer", params={"subject": sid, "perspective": "group:Main"}
    )
    assert grouped.json()["perspective"] == {"key": "group:Main", "group": "Main"}

    bad = app_client.get(f"{base}/explorer", params={"subject": sid, "perspective": "group:X"})
    assert bad.status_code == 422
    unknown = "00000000-0000-0000-0000-000000000000"
    assert app_client.get(f"{base}/explorer", params={"subject": unknown}).status_code == 404
    assert app_client.get(f"/api/side-datasets/{unknown}/stats").status_code == 404


def test_saving_small_sample_n_recomputes_the_stars(app_client: TestClient) -> None:
    """S20.3 (round 2): a new n moves the * mark at once."""
    created = _dataset(app_client)
    base = f"/api/side-datasets/{created['id']}"
    app_client.put(
        f"{base}/dictionary", json=[{"category": "Main", "group": "Main", "source": "Base"}]
    )
    sid = app_client.post(f"{base}/subjects", json={"label": "Elden Ring"}).json()["id"]
    for name in ("Margit", "Godrick", "Rennala"):
        _item(app_client, base, sid, name, 4)

    def starred() -> bool:
        rows = app_client.get(f"{base}/stats").json()["perspectives"][-1]["rows"]
        flag: bool = rows[0]["stats"]["small_sample"]
        return flag

    assert starred()  # n = 3 < 10
    params = {**created["parameters"], "small_sample_n": 3}
    app_client.put(f"{base}/parameters", json=params).raise_for_status()
    assert not starred()
