"""Stage 49 (ADR-0025): a ❤️ follows its session's PERIOD change. It is removed, or for a 🏆
ENTRY moved to the new PERIOD (over its cap allowed). The session PATCH names the old / new
PERIODS left over their cap, so the entry page can offer a trim."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mediary.hall_of_fame.service import reconcile_period_favourites
from mediary.imports.report import ImportReport, reconcile_favourites
from mediary.library.enums import Status
from mediary.library.models import EntrySession, Period
from tests.api.test_entries import add_game
from tests.api.test_hall_of_fame import finished_in, heart, period_of, set_caps


def _move(client: TestClient, session_id: str, **body: Any) -> dict[str, Any]:
    response = client.patch(f"/api/sessions/{session_id}", json=body)
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def _titles(client: TestClient, period: str) -> list[str]:
    state = client.get("/api/hall-of-fame").json()
    found = [p for p in state["periods"] if p["period_name"] == period]
    return [item["title"] for item in found[0]["items"]] if found else []


def _trophy(client: TestClient, entry_id: str) -> None:
    assert client.post("/api/hall-of-fame/all-time", json={"entry_id": entry_id}).status_code == 200


def test_a_moved_session_loses_its_heart(app_client: TestClient) -> None:
    """The owner's scenario: a 2023 ❤️ whose playthrough was really in 2024."""
    assert set_caps(app_client, step=1).status_code == 200
    game = finished_in(app_client, "Moved", "2023-06-01")
    finished_in(app_client, "Stays", "2023-07-01")
    finished_in(app_client, "In 2024", "2024-03-01")
    session_id = game["sessions"][0]["id"]
    assert heart(app_client, session_id).status_code == 200

    result = _move(app_client, session_id, finish_date="2024-06-01")

    assert _titles(app_client, "2023") == []
    assert _titles(app_client, "2024") == []
    assert result["hof"]["period_favourites"] == []
    assert result["over_cap_periods"] == []


def test_a_hand_picked_period_moves_the_heart_away(app_client: TestClient) -> None:
    """An undated session's PERIOD is picked by hand; changing it drops the ❤️ as well."""
    assert set_caps(app_client, step=1).status_code == 200
    finished_in(app_client, "Dated 2024", "2024-03-01")
    finished_in(app_client, "Dated 2023", "2023-03-01")
    periods = {p["name"]: p["id"] for p in app_client.get("/api/periods").json()}
    game = add_game(app_client, "Undated")
    session_id = game["sessions"][0]["id"]
    _move(app_client, session_id, status="finished", period_id=periods["2023"])
    assert heart(app_client, session_id).status_code == 200

    _move(app_client, session_id, period_id=periods["2024"])

    assert "Undated" not in _titles(app_client, "2023") + _titles(app_client, "2024")


def test_back_to_backlog_removes_the_heart_also_for_a_trophy(app_client: TestClient) -> None:
    game = finished_in(app_client, "Shelved", "2024-03-01")
    session_id = game["sessions"][0]["id"]
    _trophy(app_client, game["id"])
    assert heart(app_client, session_id).status_code == 200

    result = _move(
        app_client, session_id, status="backlog", finish_date=None, finish_precision="unknown"
    )

    assert result["hof"]["all_time"] is True  # 🏆 is per MEDIUM, it stays
    assert result["hof"]["period_favourites"] == []


def test_a_trophy_takes_its_heart_into_a_full_period_and_asks_for_a_trim(
    app_client: TestClient,
) -> None:
    """A 🏆 ENTRY's ❤️ moves along and takes a slot; a full list goes over its cap."""
    assert set_caps(app_client, step=4, low=1, high=1).status_code == 200  # cap 1 everywhere
    star = finished_in(app_client, "Star", "2023-06-01")
    resident = finished_in(app_client, "Resident", "2024-02-01")
    _trophy(app_client, star["id"])
    star_session = star["sessions"][0]["id"]
    assert heart(app_client, star_session).status_code == 200
    assert heart(app_client, resident["sessions"][0]["id"]).status_code == 200

    result = _move(app_client, star_session, finish_date="2024-06-01")

    assert _titles(app_client, "2024") == ["Resident", "Star"]
    assert [f["period_name"] for f in result["hof"]["period_favourites"]] == ["2024"]
    [over] = result["over_cap_periods"]
    assert (over["period_name"], over["reason"], over["cap"], over["n"]) == (
        "2024",
        "over_cap",
        1,
        2,
    )
    assert [item["title"] for item in over["candidates"]] == ["Resident", "Star"]
    assert period_of(app_client.get("/api/hall-of-fame").json(), "2024")["over_cap"] is True

    trimmed = app_client.post(
        f"/api/hall-of-fame/period-favourites/{over['period_id']}/trim",
        json={"medium": "game", "session_ids": [resident["sessions"][0]["id"]]},
    )
    assert trimmed.status_code == 200
    assert _titles(app_client, "2024") == ["Star"]


def test_a_trophy_whose_entry_already_has_a_heart_there_keeps_one(app_client: TestClient) -> None:
    """One ❤️ per ENTRY per PERIOD: the moved row is dropped, the replay's ❤️ stays."""
    assert set_caps(app_client, step=1).status_code == 200
    game = finished_in(app_client, "Replayed", "2023-04-01")
    first = game["sessions"][0]["id"]
    replay = app_client.post(f"/api/entries/{game['id']}/sessions", json={}).json()
    replay_id = replay["sessions"][-1]["id"]
    _move(app_client, replay_id, status="finished", finish_date="2024-09-01")
    _trophy(app_client, game["id"])
    assert heart(app_client, first).status_code == 200
    assert heart(app_client, replay_id).status_code == 200

    _move(app_client, first, finish_date="2024-02-01")

    state = app_client.get("/api/hall-of-fame").json()
    assert [i["session_id"] for i in period_of(state, "2024")["items"]] == [replay_id]
    assert _titles(app_client, "2023") == []


def test_the_old_period_left_over_its_cap_is_named(app_client: TestClient) -> None:
    """Moving a played entry out shrinks the old PERIOD's cap (n falls): the PATCH names it."""
    assert set_caps(app_client, step=2).status_code == 200  # cap = ceil(n / 2)
    a, b, c, d = (finished_in(app_client, t, "2023-05-01") for t in ("A", "B", "C", "D"))
    for game in (a, b):
        assert heart(app_client, game["sessions"][0]["id"]).status_code == 200
    # 2023: n = 4 → cap 2, two ❤️. C leaves: n = 3 → cap 2, still fine.
    assert (
        _move(app_client, c["sessions"][0]["id"], finish_date="2024-01-05")["over_cap_periods"]
        == []
    )

    # D leaves too: n = 2 → cap 1, two ❤️.
    result = _move(app_client, d["sessions"][0]["id"], finish_date="2024-01-06")

    [over] = result["over_cap_periods"]
    assert (over["period_name"], over["cap"], over["n"]) == ("2023", 1, 2)
    assert [item["title"] for item in over["candidates"]] == ["A", "B"]
    assert _move(app_client, a["sessions"][0]["id"], note="no move")["over_cap_periods"] == []


def test_the_import_sweep_moves_hearts_and_keeps_backlog_ones(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    """An importer re-places sessions itself (`assign_period`) and then runs the sweep before it
    commits. A session with no PERIOD keeps its ❤️ there (an imported Backlog row, stage 30)."""
    assert set_caps(app_client, step=1).status_code == 200
    plain, star = (finished_in(app_client, t, "2023-05-01") for t in ("Plain", "Star"))
    finished_in(app_client, "In 2024", "2024-05-01")
    _trophy(app_client, star["id"])
    for game in (plain, star):
        assert heart(app_client, game["sessions"][0]["id"]).status_code == 200
    with sessions.begin() as db:
        y2024 = db.scalars(select(Period).where(Period.name == "2024")).one()
        for game in (plain, star):  # as an importer's re-placement would
            row = db.get(EntrySession, uuid.UUID(game["sessions"][0]["id"]))
            assert row is not None
            row.period = y2024
        report = ImportReport(importer="test", dry_run=False)
        reconcile_favourites(db, report)

    assert report.counts == {
        "period favourites moved": 1,
        "period favourites removed": 1,
        "empty yearly periods removed": 1,  # 2023 is left empty (stage 51)
    }
    assert _titles(app_client, "2023") == []
    assert _titles(app_client, "2024") == ["Star"]

    backlog = finished_in(app_client, "Shelved", "2024-06-01")
    assert heart(app_client, backlog["sessions"][0]["id"]).status_code == 200
    with sessions.begin() as db:  # an older import: a Backlog row's ❤️ on its sheet's PERIOD
        row = db.get(EntrySession, uuid.UUID(backlog["sessions"][0]["id"]))
        assert row is not None
        row.status, row.period = Status.BACKLOG, None
        assert reconcile_period_favourites(db).removed == 0
    assert "Shelved" in _titles(app_client, "2024")


def _three_played_two_hearts(client: TestClient) -> tuple[dict[str, Any], dict[str, Any]]:
    """A, B, C finished in 2023 with step 2: cap ceil(3 / 2) = 2, A and B ❤️ (2 / 2). Losing C
    from 2023 shrinks the cap to 1, so the list goes over it. Returns (A, C)."""
    assert set_caps(client, step=2).status_code == 200
    a = finished_in(client, "A", "2023-03-01")
    b = finished_in(client, "B", "2023-04-01")
    c = finished_in(client, "C", "2023-05-01")
    for entry in (a, b):
        assert heart(client, entry["sessions"][0]["id"]).status_code == 200
    return a, c


def test_deleting_a_session_offers_the_trim_it_made_necessary(app_client: TestClient) -> None:
    """Stage 51 (ADR-0027): the session delete names the PERIOD left over its cap."""
    _, c = _three_played_two_hearts(app_client)
    played = c["sessions"][0]["id"]
    app_client.post(f"/api/entries/{c['id']}/sessions").raise_for_status()

    result = app_client.delete(f"/api/sessions/{played}")

    assert result.status_code == 200
    [over] = result.json()["over_cap_periods"]
    assert (over["period_name"], over["cap"], len(over["candidates"])) == ("2023", 1, 2)


def test_deleting_an_entry_offers_the_trim_it_made_necessary(app_client: TestClient) -> None:
    _, c = _three_played_two_hearts(app_client)

    result = app_client.delete(f"/api/entries/{c['id']}")

    assert result.status_code == 200
    assert [p["period_name"] for p in result.json()["over_cap_periods"]] == ["2023"]


def test_a_merge_offers_the_trim_it_made_necessary(app_client: TestClient) -> None:
    a, c = _three_played_two_hearts(app_client)

    result = app_client.post(f"/api/entries/{c['id']}/merge", json={"target_entry_id": a["id"]})

    assert result.status_code == 200
    assert [p["period_name"] for p in result.json()["over_cap_periods"]] == ["2023"]


def test_a_delete_within_the_cap_offers_nothing(app_client: TestClient) -> None:
    assert set_caps(app_client, step=1).status_code == 200
    finished_in(app_client, "Kept", "2023-03-01")
    gone = finished_in(app_client, "Gone", "2023-04-01")

    result = app_client.delete(f"/api/entries/{gone['id']}")

    assert result.json()["over_cap_periods"] == []
