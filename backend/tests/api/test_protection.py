"""The API of PROTECTED entries and DELETED ENTRIES (stage 48, ADR-0023), the merge into a
protected entry (audit row 13), and the library's Platform column from COPIES (feature A)."""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from mediary.library.enums import CopyFormat
from tests.api.test_entries import add_game, platform_id


def library_items(client: TestClient) -> dict[str, dict[str, Any]]:
    groups = client.get("/api/library", params={"medium": "game"}).json()["groups"]
    return {item["title"]: item for group in groups for item in group["items"]}


def test_a_new_entry_is_unprotected_and_the_switch_has_three_states(
    app_client: TestClient,
) -> None:
    entry = add_game(app_client, "Celeste")
    assert (entry["protected"], entry["protected_effective"]) == (None, False)
    url = f"/api/entries/{entry['id']}"

    on = app_client.patch(url, json={"protected": True}).json()
    assert (on["protected"], on["protected_effective"]) == (True, True)
    # The MEDIUM's default protects an entry without its own switch.
    settings = app_client.get("/api/settings").json()
    settings["protected_by_default"] = {"game": True}
    assert app_client.put("/api/settings", json=settings).status_code == 200
    unset = app_client.patch(url, json={"protected": None}).json()
    assert (unset["protected"], unset["protected_effective"]) == (None, True)
    off = app_client.patch(url, json={"protected": False}).json()
    assert (off["protected"], off["protected_effective"]) == (False, False)
    # A patch that leaves the switch out keeps it.
    assert app_client.patch(url, json={"priority": 3}).json()["protected"] is False


def test_enrich_is_refused_for_a_protected_entry(app_client: TestClient) -> None:
    entry = add_game(app_client, "Celeste")
    app_client.patch(f"/api/entries/{entry['id']}", json={"protected": True})

    response = app_client.post(f"/api/entries/{entry['id']}/enrich")

    assert response.status_code == 409
    assert "unprotect" in response.json()["detail"]


def test_a_deleted_entry_is_listed_and_restored(app_client: TestClient) -> None:
    entry = add_game(app_client, "Celeste", external_ids={"steam": "504230"})
    assert app_client.delete(f"/api/entries/{entry['id']}").status_code == 200

    [deleted] = app_client.get("/api/deleted-entries").json()

    assert (deleted["title"], deleted["medium"], deleted["year"]) == ("Celeste", "game", 2020)
    assert deleted["keys"] == ["id:steam:504230"]
    restored = app_client.post(f"/api/deleted-entries/{deleted['id']}/restore")
    assert restored.status_code == 204
    assert app_client.get("/api/deleted-entries").json() == []
    assert app_client.post(f"/api/deleted-entries/{deleted['id']}/restore").status_code == 404


def test_a_merge_into_a_protected_entry_keeps_its_values(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    kept = add_game(app_client, "Celeste")
    duplicate = add_game(
        app_client, "Celeste Classic", polish_title="Celeste PL", length=8.0, priority=2
    )
    pc = platform_id(sessions, "PC")
    app_client.post(f"/api/entries/{duplicate['id']}/copies", json={"platform_id": pc})
    app_client.patch(f"/api/entries/{kept['id']}", json={"protected": True})

    merged = app_client.post(
        f"/api/entries/{duplicate['id']}/merge", json={"target_entry_id": kept["id"]}
    ).json()

    work = merged["entry"]["work"]
    assert (work["polish_title"], work["length"], merged["entry"]["priority"]) == (
        None,
        None,
        None,
    )
    assert "every field of the protected entry" in merged["kept"]
    assert merged["moved"]["copies"] == 1  # the duplicate's rows still move: the owner asked


def test_the_platform_column_falls_back_to_the_copies(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    """Dark Souls II's case: a Steam COPY, no SESSION PLATFORM, fetched "windows" in details."""
    entry = add_game(app_client, "Dark Souls II", details={"platforms": ["windows"]})
    assert library_items(app_client)["Dark Souls II"]["platform"] is None
    steam = platform_id(sessions, "Steam", ["game"], CopyFormat.DIGITAL)
    app_client.post(f"/api/entries/{entry['id']}/copies", json={"platform_id": steam})

    assert library_items(app_client)["Dark Souls II"]["platform"] == "Steam"
    # A SESSION's PLATFORM wins over the COPIES.
    switch = platform_id(sessions, "Switch", ["game"])
    session_id = entry["sessions"][0]["id"]
    app_client.patch(f"/api/sessions/{session_id}", json={"platform_id": switch})
    assert library_items(app_client)["Dark Souls II"]["platform"] == "Switch"
