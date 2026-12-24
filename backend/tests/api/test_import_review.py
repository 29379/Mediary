import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from mediary.imports.review import ReviewKind, queue_review
from mediary.library.models import EntrySession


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


def _game(client: TestClient, title: str) -> dict[str, Any]:
    response = client.post(
        "/api/entries", json={"medium": "game", "title": title, "release_date": "2020-01-01"}
    )
    assert response.status_code == 201, response.text
    entry: dict[str, Any] = response.json()
    return entry


def test_sessions_to_tidy(app_client: TestClient, sessions: sessionmaker[Session]) -> None:
    undated = _game(app_client, "Undated")["sessions"][0]["id"]
    dated = _game(app_client, "Dated")["sessions"][0]["id"]
    backlog = _game(app_client, "Backlog")["sessions"][0]["id"]
    unsplit = _game(app_client, "Unsplit")["sessions"][0]["id"]
    app_client.patch(f"/api/sessions/{undated}", json={"status": "dropped"})
    app_client.patch(
        f"/api/sessions/{dated}", json={"status": "finished", "finish_date": "2024-05-01"}
    )
    with sessions.begin() as db:
        session = db.get(EntrySession, uuid.UUID(unsplit))
        assert session is not None
        session.quality, session.enjoyment, session.unsplit = 8, 8, True

    listed = app_client.get("/api/import-review/sessions").json()
    by_title = {row["title"]: row for row in listed}
    assert set(by_title) == {"Undated", "Unsplit"}
    assert by_title["Undated"]["needs_period"] is True
    assert by_title["Undated"]["unsplit"] is False
    assert by_title["Unsplit"]["needs_period"] is False
    assert by_title["Unsplit"]["quality"] == 4
    assert backlog not in {row["session_id"] for row in listed}

    period = app_client.get("/api/periods").json()[0]["id"]
    app_client.patch(f"/api/sessions/{undated}", json={"period_id": period})
    app_client.patch(f"/api/sessions/{unsplit}", json={"quality": 3, "enjoyment": 5})
    assert app_client.get("/api/import-review/sessions").json() == []
