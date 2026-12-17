import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from mediary.imports.review import ReviewKind, queue_review


def _seed(sessions: sessionmaker[Session]) -> uuid.UUID:
    with sessions.begin() as db:
        item = queue_review(
            db,
            importer="spreadsheet",
            kind=ReviewKind.CONFLICT,
            source_key="2025:hades",
            title="Hades: quality rating",
            payload={"rating": 4},
            candidates=[{"value": 8, "source": "spreadsheet"}, {"value": 9, "source": "rawg"}],
        )
        return item.id


def test_list_and_resolve(app_client: TestClient, sessions: sessionmaker[Session]) -> None:
    item_id = _seed(sessions)

    listed = app_client.get("/api/import-review").json()
    assert [item["id"] for item in listed] == [str(item_id)]
    assert listed[0]["kind"] == "conflict"

    response = app_client.post(
        f"/api/import-review/{item_id}/resolve", json={"action": "pick", "candidate_index": 1}
    )
    assert response.status_code == 200
    assert response.json()["state"] == "picked"
    assert response.json()["choice"] == {"value": 9, "source": "rawg"}
    assert app_client.get("/api/import-review").json() == []
    picked = app_client.get("/api/import-review", params={"state": "picked"}).json()
    assert [item["id"] for item in picked] == [str(item_id)]


def test_keep_unmatched(app_client: TestClient, sessions: sessionmaker[Session]) -> None:
    item_id = _seed(sessions)

    response = app_client.post(
        f"/api/import-review/{item_id}/resolve", json={"action": "keep_unmatched"}
    )
    assert response.json()["state"] == "unmatched"
    assert response.json()["choice"] is None


def test_invalid_pick_is_422(app_client: TestClient, sessions: sessionmaker[Session]) -> None:
    item_id = _seed(sessions)

    response = app_client.post(f"/api/import-review/{item_id}/resolve", json={"action": "pick"})
    assert response.status_code == 422
    assert app_client.get("/api/import-review").json()[0]["state"] == "open"


def test_unknown_item_is_404(app_client: TestClient) -> None:
    response = app_client.post(
        f"/api/import-review/{uuid.uuid4()}/resolve", json={"action": "confirm"}
    )
    assert response.status_code == 404


def test_conflict_fields_and_a_searched_candidate(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    item_id = _seed(sessions)
    url = f"/api/import-review/{item_id}/resolve"

    split = app_client.post(url, json={"action": "pick", "fields": {"quality": 0, "enjoyment": 1}})
    assert split.status_code == 200
    assert split.json()["choice"]["fields"]["enjoyment"] == {"value": 9, "source": "rawg"}

    found = {"source": "steam", "source_id": "1145360", "title": "Hades"}
    picked = app_client.post(url, json={"action": "pick", "candidate": found}).json()
    assert picked["choice"] == found
    assert picked["candidates"][-1] == found
