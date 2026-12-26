"""Entry, session, copy and pin routes, and the library list re-sorting after changes."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from mediary.library.enums import CopyFormat
from mediary.library.models import EntrySession, Platform


def add_game(client: TestClient, title: str, **fields: Any) -> dict[str, Any]:
    """A released game (2020) unless the fields say otherwise."""
    body = {"medium": "game", "title": title, "release_date": "2020-01-01", **fields}
    response = client.post("/api/entries", json=body)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def library_titles(client: TestClient) -> dict[str, list[str]]:
    groups = client.get("/api/library", params={"medium": "game"}).json()["groups"]
    return {group["key"]: [item["title"] for item in group["items"]] for group in groups}


def platform_id(
    sessions: sessionmaker[Session],
    name: str = "PC",
    media: list[str] | None = None,
    fmt: CopyFormat = CopyFormat.PHYSICAL,
) -> str:
    with sessions.begin() as db:
        platform = Platform(name=name, media=media or [], format=fmt)
        db.add(platform)
        db.flush()
        return str(platform.id)


def test_create_and_get_entry(app_client: TestClient) -> None:
    created = add_game(
        app_client,
        "Hollow Knight",
        polish_title="Pusty Rycerz",
        release_date="2017-06-15",
        release_precision="year",
        length=27.5,
        external_ids={"steam": "367520", "wikidata": "Q21652366"},
        priority=2,
    )
    assert created["work"]["release_date"] == "2017-01-01"
    assert created["status"] == "backlog"
    assert len(created["sessions"]) == 1
    assert created["cover"]["generated"] is True
    assert "title-tile" in created["cover"]["thumb"]
    links = {i["source"]: i["url"] for i in created["work"]["external_ids"]}
    assert links["steam"] == "https://store.steampowered.com/app/367520"

    fetched = app_client.get(f"/api/entries/{created['id']}").json()
    assert fetched == created
    assert app_client.get(f"/api/entries/{uuid.uuid4()}").status_code == 404


def test_duplicate_external_id_is_409_with_the_owner(app_client: TestClient) -> None:
    first = add_game(app_client, "Celeste", external_ids={"steam": "504230"})
    response = app_client.post(
        "/api/entries",
        json={"medium": "game", "title": "Celeste 2", "external_ids": {"steam": "504230"}},
    )
    assert response.status_code == 409
    assert response.json()["detail"]["entry_id"] == first["id"]


def test_same_title_is_409_unless_forced(app_client: TestClient) -> None:
    """S15.4: Halo 3 added by hand (no external IDs) a second and third time."""
    first = add_game(app_client, "Halo 3", release_date="2007-09-25", external_ids={"steam": "1"})
    by_hand = {"medium": "game", "title": "halo 3", "priority": 4}
    response = app_client.post("/api/entries", json=by_hand)
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert (detail["entry_id"], detail["by_title"]) == (first["id"], True)
    same_year = {**by_hand, "title": "HALO III", "release_date": "2007-01-01"}
    assert app_client.post("/api/entries", json=same_year).status_code == 409
    other_year = {**by_hand, "release_date": "2030-01-01"}
    assert app_client.post("/api/entries", json=other_year).status_code == 201
    forced = app_client.post("/api/entries", json={**by_hand, "force": True})
    assert forced.status_code == 201
    other_medium = {**by_hand, "medium": "film"}
    assert app_client.post("/api/entries", json=other_medium).status_code == 201


def test_update_entry_priority_tags(app_client: TestClient) -> None:
    entry = add_game(app_client, "Hades", priority=3)
    patched = app_client.patch(
        f"/api/entries/{entry['id']}", json={"tags": ["roguelike", "co-op", "roguelike"]}
    ).json()
    assert patched["priority"] == 3  # untouched
    assert patched["tags"] == ["co-op", "roguelike"]
    assert patched["want_lines"] == []  # WANT is its own lines (stage 31)
    cleared = app_client.patch(f"/api/entries/{entry['id']}", json={"priority": None}).json()
    assert cleared["priority"] is None
    assert app_client.patch(f"/api/entries/{entry['id']}", json={"priority": 11}).status_code == 422


def test_delete_entry(app_client: TestClient) -> None:
    entry = add_game(app_client, "Gone", external_ids={"steam": "1"})
    assert app_client.delete(f"/api/entries/{entry['id']}").status_code == 200
    assert app_client.get(f"/api/entries/{entry['id']}").status_code == 404
    add_game(app_client, "Gone again", external_ids={"steam": "1"})  # the id is free again


def test_library_re_sorts_after_a_change(app_client: TestClient) -> None:
    add_game(app_client, "Long", length=40, priority=1)  # 2 + 1.5 = 3.5
    short = add_game(app_client, "Short", length=10, priority=3)  # 0.5 + 4.5 = 5.0
    assert library_titles(app_client)["backlog"] == ["Long", "Short"]

    app_client.patch(f"/api/entries/{short['id']}", json={"priority": 1})  # 0.5 + 1.5 = 2.0
    assert library_titles(app_client)["backlog"] == ["Short", "Long"]

    session_id = short["sessions"][0]["id"]
    app_client.patch(f"/api/sessions/{session_id}", json={"status": "finished"})
    titles = library_titles(app_client)
    assert titles["finished"] == ["Short"]
    assert titles["backlog"] == ["Long"]


def test_session_update_dates_period_and_ratings(app_client: TestClient) -> None:
    entry = add_game(app_client, "Outer Wilds")
    session_id = entry["sessions"][0]["id"]
    updated = app_client.patch(
        f"/api/sessions/{session_id}",
        json={
            "status": "finished",
            "finish_date": "2025-03-20",
            "finish_precision": "month",
            "quality": 5,
            "enjoyment": 4.5,
            "note": "Wow.",
        },
    ).json()
    [session] = updated["sessions"]
    assert session["finish_date"] == "2025-03-01"
    assert session["period_name"] == "2025"  # a yearly period, created on demand
    assert (session["quality"], session["enjoyment"]) == (5, 4.5)
    assert (updated["quality"], updated["status"]) == (5, "finished")
    assert app_client.get("/api/periods").json()[0]["name"] == "2025"

    bad = app_client.patch(f"/api/sessions/{session_id}", json={"quality": 4.2})
    assert bad.status_code == 422
    cleared = app_client.patch(f"/api/sessions/{session_id}", json={"finish_date": None}).json()
    assert cleared["sessions"][0]["finish_precision"] == "unknown"


def test_session_finish_before_start_is_refused(app_client: TestClient) -> None:
    """S13.2: a session may not run from Dec 2026 back to 1900."""
    entry = add_game(app_client, "The NOexistenceN of you AND me")
    session_id = entry["sessions"][0]["id"]
    app_client.patch(
        f"/api/sessions/{session_id}",
        json={"start_date": "2026-12-05", "start_precision": "month"},
    ).raise_for_status()
    bad = app_client.patch(
        f"/api/sessions/{session_id}",
        json={"finish_date": "1900-01-01", "finish_precision": "year"},
    )
    assert bad.status_code == 422
    assert "before the start" in bad.json()["detail"]
    [session] = app_client.get(f"/api/entries/{entry['id']}").json()["sessions"]
    assert session["finish_precision"] == "unknown"
    same_year = app_client.patch(
        f"/api/sessions/{session_id}",
        json={"finish_date": "2026-01-01", "finish_precision": "year"},
    )
    assert same_year.status_code == 200


def test_a_yearly_period_left_empty_is_removed(app_client: TestClient) -> None:
    """S17.8 (round 2): a date typed as 1900 and then fixed leaves no "1900" period behind."""
    entry = add_game(app_client, "Typo")
    session_id = entry["sessions"][0]["id"]
    app_client.patch(
        f"/api/sessions/{session_id}",
        json={"status": "finished", "finish_date": "1900-01-01", "finish_precision": "year"},
    ).raise_for_status()
    assert [p["name"] for p in app_client.get("/api/periods").json()] == ["1900"]

    app_client.patch(
        f"/api/sessions/{session_id}",
        json={"finish_date": "2025-01-01", "finish_precision": "year"},
    ).raise_for_status()
    assert [p["name"] for p in app_client.get("/api/periods").json()] == ["2025"]

    app_client.delete(f"/api/entries/{entry['id']}").raise_for_status()
    assert app_client.get("/api/periods").json() == []


def test_a_dated_sessions_period_follows_its_dates(app_client: TestClient) -> None:
    """Round 3 (periods): the period can be picked only while a session has no date; dates
    and status changes place it, and Backlog sessions are not placed."""
    entry = add_game(app_client, "Celeste")
    session_id = entry["sessions"][0]["id"]
    backlog = app_client.patch(
        f"/api/sessions/{session_id}", json={"start_date": "2025-11-01"}
    ).json()
    assert backlog["sessions"][0]["period_name"] is None  # Backlog: not placed

    playing = app_client.patch(f"/api/sessions/{session_id}", json={"status": "in_progress"})
    assert playing.json()["sessions"][0]["period_name"] == "2025"  # the start's bucket

    finished = app_client.patch(
        f"/api/sessions/{session_id}", json={"status": "finished", "finish_date": "2026-03-31"}
    )
    assert finished.json()["sessions"][0]["period_name"] == "2026"  # 40 % in 2025 → newer

    period_2026 = next(p for p in app_client.get("/api/periods").json() if p["name"] == "2026")
    picked = app_client.patch(f"/api/sessions/{session_id}", json={"period_id": period_2026["id"]})
    assert picked.status_code == 422
    assert "follows its dates" in picked.json()["detail"]

    undated = app_client.patch(
        f"/api/sessions/{session_id}",
        json={"start_date": None, "finish_date": None, "period_id": period_2026["id"]},
    )
    assert undated.status_code == 200  # no dates left: the period is picked by hand


def _unsplit_entry(app_client: TestClient, sessions: sessionmaker[Session]) -> str:
    entry = add_game(app_client, "Imported")
    with sessions.begin() as db:
        session = db.get(EntrySession, uuid.UUID(entry["sessions"][0]["id"]))
        assert session is not None
        session.quality = session.enjoyment = 8
        session.unsplit = True
    return str(entry["sessions"][0]["id"])


def test_editing_a_rating_clears_unsplit(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    session_id = _unsplit_entry(app_client, sessions)
    note_only = app_client.patch(f"/api/sessions/{session_id}", json={"note": "x"}).json()
    assert note_only["sessions"][0]["unsplit"] is True
    updated = app_client.patch(f"/api/sessions/{session_id}", json={"enjoyment": 5}).json()
    assert updated["sessions"][0]["unsplit"] is False
    assert (updated["quality"], updated["enjoyment"]) == (4, 5)


def test_confirm_split_clears_unsplit(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    session_id = _unsplit_entry(app_client, sessions)
    updated = app_client.patch(f"/api/sessions/{session_id}", json={"confirm_split": True}).json()
    assert updated["sessions"][0]["unsplit"] is False
    assert updated["quality"] == 4


def test_add_and_delete_sessions(app_client: TestClient) -> None:
    entry = add_game(app_client, "Celeste")
    only = entry["sessions"][0]["id"]
    assert app_client.delete(f"/api/sessions/{only}").status_code == 409

    replay = app_client.post(f"/api/entries/{entry['id']}/sessions")
    assert replay.status_code == 201
    assert [s["sequence"] for s in replay.json()["sessions"]] == [2, 1]

    done = app_client.post(
        f"/api/entries/{entry['id']}/sessions", json={"status": "finished", "quality": 3}
    ).json()
    assert done["sessions"][0]["status"] == "finished"
    assert done["status"] == "finished"

    after = app_client.delete(f"/api/sessions/{done['sessions'][0]['id']}").json()
    assert [s["sequence"] for s in after["sessions"]] == [2, 1]
    assert after["status"] == "backlog"


def test_copies_crud_and_owned(app_client: TestClient, sessions: sessionmaker[Session]) -> None:
    pc, switch = platform_id(sessions, "PC"), platform_id(sessions, "Switch")
    entry = add_game(app_client, "Hades")
    added = app_client.post(
        f"/api/entries/{entry['id']}/copies", json={"platform_id": pc, "format": "digital"}
    )
    assert added.status_code == 201
    [copy] = added.json()["copies"]
    assert copy["platform_name"] == "PC"
    item = app_client.get("/api/library").json()["groups"][0]["items"][0]
    assert item["owned"] is True

    patched = app_client.patch(
        f"/api/copies/{copy['id']}", json={"platform_id": switch, "format": "physical"}
    ).json()
    assert patched["copies"][0]["platform_name"] == "Switch"
    bad = app_client.post(
        f"/api/entries/{entry['id']}/copies",
        json={"platform_id": str(uuid.uuid4()), "format": "digital"},
    )
    assert bad.status_code == 422
    assert app_client.delete(f"/api/copies/{copy['id']}").json()["copies"] == []
    assert [p["name"] for p in app_client.get("/api/platforms").json()] == ["PC", "Switch"]


def test_platforms_belong_to_a_medium_and_may_imply_the_format(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    """Round 4 (S26 note 4): a game takes no Blu-ray; a Blu-ray copy is always physical."""
    pc = platform_id(sessions, "PC", ["game"])
    bluray = platform_id(sessions, "Blu-ray", ["film", "tv"], CopyFormat.PHYSICAL)
    game = add_game(app_client, "Hades")
    film = add_game(app_client, "Arrival", medium="film")

    wrong = app_client.post(
        f"/api/entries/{game['id']}/copies", json={"platform_id": bluray, "format": "digital"}
    )
    assert wrong.status_code == 422
    assert "not a platform for games" in wrong.json()["detail"]
    copy = app_client.post(
        f"/api/entries/{film['id']}/copies", json={"platform_id": bluray, "format": "digital"}
    ).json()["copies"][0]
    assert copy["format"] == "physical"  # the Blu-ray decides
    patched = app_client.patch(f"/api/copies/{copy['id']}", json={"format": "digital"}).json()
    assert patched["copies"][0]["format"] == "physical"
    session_id = game["sessions"][0]["id"]
    assert (
        app_client.patch(f"/api/sessions/{session_id}", json={"platform_id": bluray}).status_code
        == 422
    )

    films = app_client.get("/api/platforms", params={"medium": "film"}).json()
    assert [(p["name"], p["media"], p["format"]) for p in films] == [
        ("Blu-ray", ["film", "tv"], "physical")
    ]
    assert [p["name"] for p in app_client.get("/api/platforms").json()] == ["Blu-ray", "PC"]
    assert pc in {p["id"] for p in app_client.get("/api/platforms?medium=game").json()}


def test_pins_lead_their_group_in_order(app_client: TestClient) -> None:
    a = add_game(app_client, "A", priority=1)
    b = add_game(app_client, "B", priority=2)
    c = add_game(app_client, "C", priority=3)
    assert library_titles(app_client)["backlog"] == ["A", "B", "C"]

    app_client.put(f"/api/entries/{c['id']}/pin")
    pinned = app_client.put(f"/api/entries/{b['id']}/pin").json()
    assert pinned["pin_position"] == 1
    assert library_titles(app_client)["backlog"] == ["C", "B", "A"]

    order = app_client.put("/api/pins/order", json={"entry_ids": [b["id"], c["id"]]}).json()
    assert [p["pin_position"] for p in order] == [0, 1]
    assert library_titles(app_client)["backlog"] == ["B", "C", "A"]

    app_client.delete(f"/api/entries/{b['id']}/pin")
    assert library_titles(app_client)["backlog"] == ["C", "A", "B"]
    assert a["pin_position"] is None


def test_going_back_to_backlog_clears_the_period(app_client: TestClient) -> None:
    """Stage 30 (README §5): a Backlog SESSION has no PERIOD; an emptied yearly one goes."""
    entry = add_game(app_client, "Celeste")
    session_id = entry["sessions"][0]["id"]
    played = app_client.patch(
        f"/api/sessions/{session_id}", json={"status": "dropped", "finish_date": "2025-06-01"}
    ).json()
    assert played["sessions"][0]["period_name"] == "2025"

    back = app_client.patch(f"/api/sessions/{session_id}", json={"status": "backlog"}).json()
    assert back["sessions"][0]["period_id"] is None
    assert app_client.get("/api/periods").json() == []  # "2025" was left empty
