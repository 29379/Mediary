"""WORK edit routes and the per-entry Enrich / refresh job (stage 29)."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mediary.api import entries
from tests.api.test_entries import add_game


def patch_work(client: TestClient, entry: dict[str, Any], **body: Any) -> Any:
    return client.patch(f"/api/works/{entry['work']['id']}", json=body)


def put_ids(client: TestClient, entry: dict[str, Any], ids: dict[str, str]) -> Any:
    return client.put(f"/api/works/{entry['work']['id']}/external-ids", json={"external_ids": ids})


def library_item(client: TestClient, title: str) -> dict[str, Any]:
    groups = client.get("/api/library", params={"medium": "game"}).json()["groups"]
    item: dict[str, Any] = next(
        item for group in groups for item in group["items"] if item["title"] == title
    )
    return item


def test_edits_lock_the_fields_and_revert_unlocks(app_client: TestClient) -> None:
    entry = add_game(app_client, "Super Mario Oddyssey", length=10)

    response = patch_work(
        app_client,
        entry,
        original_title="Super Mario Odyssey",
        release_date="2017-10-27",
        length=12.5,
    )

    assert response.status_code == 200, response.text
    work = response.json()["work"]
    assert (work["original_title"], work["release_date"], work["release_precision"]) == (
        "Super Mario Odyssey",
        "2017-10-27",
        "day",
    )
    assert work["locks"] == {
        "original_title": "Super Mario Oddyssey",
        "release_date": {"date": "2020-01-01", "precision": "day"},
        "length": 10,
    }
    assert "locks" not in work["details"]

    reverted = app_client.post(f"/api/works/{work['id']}/revert", json={"field": "length"})
    assert reverted.json()["work"]["length"] == 10
    assert "length" not in reverted.json()["work"]["locks"]
    bad = app_client.post(f"/api/works/{work['id']}/revert", json={"field": "priority"})
    assert bad.status_code == 422


def test_creators_are_edited_locked_and_shown(app_client: TestClient) -> None:
    # Beta round, global observation 5: the creator is editable on the Details tab.
    entry = add_game(app_client, "Celeste")
    assert (entry["work"]["creators"], entry["work"]["creator_detail"]) == ([], "developers")

    work = patch_work(app_client, entry, creators=["Maddy Makes Games"]).json()["work"]

    assert work["creators"] == ["Maddy Makes Games"]
    assert work["locks"] == {"creators": []}
    assert library_item(app_client, "Celeste")["creators"] == ["Maddy Makes Games"]


def test_a_typed_length_drives_the_priority_score(app_client: TestClient) -> None:
    """AC2, the score side."""
    entry = add_game(app_client, "Celeste")
    assert library_item(app_client, "Celeste")["breakdown"]["length_estimated"] is True

    patch_work(app_client, entry, length=40)

    breakdown = library_item(app_client, "Celeste")["breakdown"]
    assert (breakdown["est_hours"], breakdown["length_estimated"]) == (40, False)


def test_a_blank_title_and_a_negative_length_are_refused(app_client: TestClient) -> None:
    entry = add_game(app_client, "Celeste")
    assert patch_work(app_client, entry, original_title="").status_code == 422
    assert patch_work(app_client, entry, original_title="   ").status_code == 422
    assert patch_work(app_client, entry, length=-1).status_code == 422


def test_external_ids_are_added_changed_and_removed(app_client: TestClient) -> None:
    entry = add_game(app_client, "Hades", external_ids={"rawg": "hades"})

    response = put_ids(app_client, entry, {"steam": "1145360", "wikidata": "Q61944624"})

    assert response.status_code == 200, response.text
    work = response.json()["work"]
    assert {i["source"]: i["value"] for i in work["external_ids"]} == {
        "steam": "1145360",
        "wikidata": "Q61944624",
    }
    assert set(work["locks"]) == {"ids:rawg", "ids:steam", "ids:wikidata"}
    assert next(i for i in work["external_ids"] if i["source"] == "steam")["url"]


def test_a_malformed_or_unknown_id_is_422(app_client: TestClient) -> None:
    entry = add_game(app_client, "Hades")
    bad = put_ids(app_client, entry, {"steam": "../../etc"})
    assert bad.status_code == 422
    assert "not a valid steam ID" in bad.json()["detail"]
    assert put_ids(app_client, entry, {"made_up": "1"}).status_code == 422


def test_an_id_another_work_has_is_409_naming_that_entry(app_client: TestClient) -> None:
    """AC4."""
    owner = add_game(app_client, "Skyrim", external_ids={"steam": "292030"})
    other = add_game(app_client, "Skyrim Special Edition")

    response = put_ids(app_client, other, {"steam": "292030"})

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["entry_id"] == owner["id"]
    assert "'Skyrim'" in detail["message"]
    assert "Merge into" in detail["message"]
    # Keeping its own ID is no conflict.
    assert put_ids(app_client, owner, {"steam": "292030"}).status_code == 200


def test_id_sources_lists_the_patterned_sources(app_client: TestClient) -> None:
    sources = app_client.get("/api/works/id-sources").json()
    assert {"steam", "rawg", "wikidata", "tmdb_movie", "hltb"} <= set(sources)
    assert "default" not in sources


def test_an_unknown_work_is_404(app_client: TestClient) -> None:
    assert app_client.patch(f"/api/works/{uuid.uuid4()}", json={"length": 1}).status_code == 404


def test_enrich_runs_a_manual_completion_job(
    app_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[uuid.UUID, uuid.UUID, bool]] = []

    def fake(
        sessions: Any,
        settings: Any,
        work_id: uuid.UUID,
        entry_id: uuid.UUID,
        progress: Any = None,
        *,
        manual: bool = False,
    ) -> dict[str, Any]:
        calls.append((work_id, entry_id, manual))
        return {"enrichment": {"updated": 1}, "cover": None}

    monkeypatch.setattr(entries, "run_complete_entry", fake)
    entry = add_game(app_client, "Celeste")

    response = app_client.post(f"/api/entries/{entry['id']}/enrich")

    assert response.status_code == 202
    app_client.app.state.jobs.wait_idle()
    job = app_client.get(f"/api/jobs/{response.json()['job_id']}").json()
    assert (job["kind"], job["status"]) == ("enrich", "succeeded")
    assert calls == [(uuid.UUID(entry["work"]["id"]), uuid.UUID(entry["id"]), True)]
    assert app_client.post(f"/api/entries/{uuid.uuid4()}/enrich").status_code == 404
