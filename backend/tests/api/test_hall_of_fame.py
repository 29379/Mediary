"""HALL OF FAME routes: full lists answer 409 with candidates, OVER CAP lists get trimmed."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from mediary.hall_of_fame.models import AllTimeItem
from mediary.library.models import Entry
from tests.api.test_entries import add_game, library_titles


def small_caps(client: TestClient, all_time: int = 2, period: int = 2) -> None:
    body = {
        "title_first": "original",
        "hof_caps": {"game": {"all_time": all_time, "period": period}},
    }
    assert client.put("/api/settings", json=body).status_code == 200


def finished_in_2024(client: TestClient, title: str) -> dict[str, Any]:
    entry = add_game(client, title)
    return client.patch(
        f"/api/sessions/{entry['sessions'][0]['id']}",
        json={"status": "finished", "finish_date": "2024-05-01"},
    ).json()


def test_all_time_full_gives_409_then_replace(app_client: TestClient) -> None:
    small_caps(app_client)
    a, b, c = (add_game(app_client, t) for t in ("A", "B", "C"))
    for entry in (a, b):
        assert (
            app_client.post(
                "/api/hall-of-fame/all-time", json={"entry_id": entry["id"]}
            ).status_code
            == 200
        )

    full = app_client.post("/api/hall-of-fame/all-time", json={"entry_id": c["id"]})
    assert full.status_code == 409
    detail = full.json()["detail"]
    assert detail["reason"] == "full"
    assert [item["title"] for item in detail["candidates"]] == ["A", "B"]

    swapped = app_client.post(
        "/api/hall-of-fame/all-time", json={"entry_id": c["id"], "replace_entry_id": a["id"]}
    ).json()
    assert [(i["title"], i["position"]) for i in swapped["all_time"]["items"]] == [
        ("B", 0),
        ("C", 1),
    ]
    # S9.1 / S12.4: no 🏆 group in the default library order; the entries keep their status group.
    assert library_titles(app_client)["backlog"] == ["A", "B", "C"]
    assert app_client.get(f"/api/entries/{c['id']}").json()["hof"]["all_time_position"] == 1

    removed = app_client.delete(f"/api/hall-of-fame/all-time/{b['id']}").json()
    assert [(i["title"], i["position"]) for i in removed["all_time"]["items"]] == [("C", 0)]
    assert app_client.delete(f"/api/hall-of-fame/all-time/{b['id']}").status_code == 404


def test_over_cap_list_must_be_trimmed(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    small_caps(app_client)
    entries = [add_game(app_client, t) for t in ("A", "B", "C", "D")]
    with sessions.begin() as db:  # an import put three on a list capped at 2
        for position, entry in enumerate(entries[:3]):
            row = db.get(Entry, uuid.UUID(entry["id"]))
            assert row is not None
            db.add(AllTimeItem(medium="game", entry=row, position=position))

    state = app_client.get("/api/hall-of-fame", params={"medium": "game"}).json()
    assert state["all_time"]["over_cap"] is True
    blocked = app_client.post("/api/hall-of-fame/all-time", json={"entry_id": entries[3]["id"]})
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["reason"] == "over_cap"

    too_little = app_client.post(
        "/api/hall-of-fame/all-time/trim", json={"medium": "game", "entry_ids": []}
    )
    assert too_little.status_code == 422
    trimmed = app_client.post(
        "/api/hall-of-fame/all-time/trim",
        json={"medium": "game", "entry_ids": [entries[0]["id"]]},
    ).json()
    assert trimmed["all_time"]["over_cap"] is False
    assert [i["title"] for i in trimmed["all_time"]["items"]] == ["B", "C"]


def test_period_favourites(app_client: TestClient) -> None:
    small_caps(app_client, period=1)
    first = finished_in_2024(app_client, "First")
    second = finished_in_2024(app_client, "Second")
    s1, s2 = first["sessions"][0], second["sessions"][0]

    added = app_client.post("/api/hall-of-fame/period-favourites", json={"session_id": s1["id"]})
    assert added.status_code == 200
    [period] = added.json()["periods"]
    assert period["period_name"] == "2024"
    assert library_titles(app_client)["finished"] == ["First", "Second"]  # no ❤️ group (S9.1)

    full = app_client.post("/api/hall-of-fame/period-favourites", json={"session_id": s2["id"]})
    assert full.status_code == 409
    assert full.json()["detail"]["candidates"][0]["session_id"] == s1["id"]
    swapped = app_client.post(
        "/api/hall-of-fame/period-favourites",
        json={"session_id": s2["id"], "replace_session_id": s1["id"]},
    ).json()
    assert [i["title"] for i in swapped["periods"][0]["items"]] == ["Second"]
    entry = app_client.get(f"/api/entries/{second['id']}").json()
    assert entry["hof"]["period_favourites"][0]["period_name"] == "2024"
    assert entry["sessions"][0]["favourite_in"] == [period["period_id"]]

    gone = app_client.delete(
        f"/api/hall-of-fame/period-favourites/{period['period_id']}/{s2['id']}"
    )
    assert gone.json()["periods"] == []

    no_period = add_game(app_client, "Undated")
    response = app_client.post(
        "/api/hall-of-fame/period-favourites", json={"session_id": no_period["sessions"][0]["id"]}
    )
    assert response.status_code == 422


def test_deleting_an_entry_renumbers_the_list(app_client: TestClient) -> None:
    a, b = add_game(app_client, "A"), add_game(app_client, "B")
    for entry in (a, b):
        app_client.post("/api/hall-of-fame/all-time", json={"entry_id": entry["id"]})
    app_client.delete(f"/api/entries/{a['id']}")
    state = app_client.get("/api/hall-of-fame").json()
    assert [(i["title"], i["position"]) for i in state["all_time"]["items"]] == [("B", 0)]


def test_a_backlog_session_cannot_be_a_period_favourite(app_client: TestClient) -> None:
    """Stage 13 note: Toy Story 2's Backlog session could be added to the period favourites."""
    entry = add_game(app_client, "Toy Story 2")
    session_id = entry["sessions"][0]["id"]
    # Round 3: a dated Backlog session is not placed in a period, so pick one by hand.
    other = add_game(app_client, "Limbo")
    app_client.patch(
        f"/api/sessions/{other['sessions'][0]['id']}",
        json={"status": "finished", "finish_date": "2024-05-01"},
    ).raise_for_status()
    [period] = app_client.get("/api/periods").json()
    # Stage 30: a Backlog session has no PERIOD, so one can't be set on it either.
    no_period = app_client.patch(f"/api/sessions/{session_id}", json={"period_id": period["id"]})
    assert no_period.status_code == 422
    assert "Backlog session has no period" in no_period.json()["detail"]
    body = {"session_id": session_id}
    refused = app_client.post("/api/hall-of-fame/period-favourites", json=body)
    assert refused.status_code == 422

    app_client.patch(
        f"/api/sessions/{session_id}", json={"status": "in_progress", "period_id": period["id"]}
    ).raise_for_status()
    assert app_client.post("/api/hall-of-fame/period-favourites", json=body).status_code == 200
