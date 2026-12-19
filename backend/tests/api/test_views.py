from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from mediary.views.service import seed_policies

CONFIG: dict[str, Any] = {
    "groups": [{"key": "done", "label": "Done", "status": ["finished"]}],
    "sort": [{"key": "enjoyment", "descending": True}],
    "weights": {"length": 0.05, "priority": 1.5, "owned": 0},
}


def test_policy_crud_and_defaults(app_client: TestClient, sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as db:
        seed_policies(db)
    policies = {p["name"]: p for p in app_client.get("/api/sort-policies").json()}
    assert set(policies) == {"Library order", "Spreadsheet order"}
    seeded = policies["Library order"]  # the default since S9.1
    assert "game" in seeded["default_for"]
    assert policies["Spreadsheet order"]["default_for"] == []

    created = app_client.post("/api/sort-policies", json={"name": "Mine", "config": CONFIG})
    assert created.status_code == 201
    policy_id = created.json()["id"]
    assert created.json()["config"]["groups"][0]["status"] == ["finished"]
    duplicate = app_client.post("/api/sort-policies", json={"name": "Mine", "config": CONFIG})
    assert duplicate.status_code == 409

    renamed = app_client.patch(f"/api/sort-policies/{policy_id}", json={"name": "Mine 2"})
    assert renamed.json()["name"] == "Mine 2"

    defaults = app_client.put("/api/sort-policies/defaults/game", json={"policy_id": policy_id})
    assert defaults.json()["game"] == policy_id
    assert app_client.get(f"/api/sort-policies/{policy_id}").json()["default_for"] == ["game"]
    assert app_client.delete(f"/api/sort-policies/{policy_id}").status_code == 409

    app_client.put("/api/sort-policies/defaults/game", json={"policy_id": seeded["id"]})
    assert app_client.delete(f"/api/sort-policies/{policy_id}").status_code == 204
    assert app_client.get(f"/api/sort-policies/{policy_id}").status_code == 404


def test_invalid_policy_and_scope_are_rejected(app_client: TestClient) -> None:
    bad = {**CONFIG, "sort": [{"key": "popularity"}]}
    assert (
        app_client.post("/api/sort-policies", json={"name": "X", "config": bad}).status_code == 422
    )
    dup_groups = {**CONFIG, "groups": CONFIG["groups"] * 2}
    response = app_client.post("/api/sort-policies", json={"name": "X", "config": dup_groups})
    assert response.status_code == 422
    created = app_client.post("/api/sort-policies", json={"name": "X", "config": CONFIG}).json()
    response = app_client.put(
        "/api/sort-policies/defaults/comics", json={"policy_id": created["id"]}
    )
    assert response.status_code == 422


def test_view_crud(app_client: TestClient) -> None:
    policy = app_client.post("/api/sort-policies", json={"name": "P", "config": CONFIG}).json()
    body = {
        "name": "My games",
        "medium": "game",
        "layout": "grid",
        "columns": ["title", "score"],
        "filters": {"status": ["backlog"]},
        "policy_id": policy["id"],
    }
    created = app_client.post("/api/views", json=body)
    assert created.status_code == 201
    view = created.json()
    assert view["layout"] == "grid"
    assert app_client.post("/api/views", json=body).status_code == 409

    unknown = {**body, "name": "Other", "policy_id": "00000000-0000-0000-0000-000000000000"}
    assert app_client.post("/api/views", json=unknown).status_code == 422

    replaced = app_client.put(f"/api/views/{view['id']}", json={**body, "policy_id": None})
    assert replaced.json()["policy_id"] is None
    assert [v["name"] for v in app_client.get("/api/views", params={"medium": "game"}).json()] == [
        "My games"
    ]
    assert app_client.get("/api/views", params={"medium": "book"}).json() == []

    assert app_client.delete(f"/api/views/{view['id']}").status_code == 204
    assert app_client.get(f"/api/views/{view['id']}").status_code == 404
