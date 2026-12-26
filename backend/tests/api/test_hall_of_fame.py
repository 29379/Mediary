"""HALL OF FAME routes: full lists answer 409 with candidates, OVER CAP lists get trimmed."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.library.models import Entry
from mediary.library.rules import yearly_period
from tests.api.test_entries import add_game, library_titles


def set_caps(client: TestClient, all_time: int = 2, step: int = 4, low: int = 1, high: int = 10):
    caps = {"all_time": all_time, "period_step": step, "period_min": low, "period_max": high}
    return client.put("/api/settings", json={"title_first": "original", "hof_caps": {"game": caps}})


def small_caps(client: TestClient, all_time: int = 2, period: int = 2) -> None:
    """A fixed ❤️ cap: min = max = `period`."""
    assert set_caps(client, all_time, 1, period, period).status_code == 200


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
    # Stage 45: a PERIOD with played entries stays listed, with its cap and n.
    [left] = gone.json()["periods"]
    assert (left["period_name"], left["items"], left["n"], left["cap"]) == ("2024", [], 2, 1)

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


def finished_in(client: TestClient, title: str, day: str) -> dict[str, Any]:
    entry = add_game(client, title)
    return client.patch(
        f"/api/sessions/{entry['sessions'][0]['id']}",
        json={"status": "finished", "finish_date": day},
    ).json()


def heart(client: TestClient, session_id: str) -> Any:
    return client.post("/api/hall-of-fame/period-favourites", json={"session_id": session_id})


def period_of(state: dict[str, Any], name: str) -> dict[str, Any]:
    return next(p for p in state["periods"] if p["period_name"] == name)


def test_the_period_cap_follows_what_was_played(app_client: TestClient) -> None:
    """ADR-0020: cap = clamp(ceil(n / step), min, max); a shrinking cap marks OVER CAP and
    removes nothing; a Settings change applies at once."""
    games = [finished_in(app_client, f"G{i}", "2024-05-01") for i in range(5)]
    state = app_client.get("/api/hall-of-fame").json()
    assert (period_of(state, "2024")["n"], period_of(state, "2024")["cap"]) == (5, 2)

    for game in games[:2]:
        assert heart(app_client, game["sessions"][0]["id"]).status_code == 200
    full = heart(app_client, games[2]["sessions"][0]["id"])
    assert full.status_code == 409
    assert (full.json()["detail"]["reason"], full.json()["detail"]["cap"]) == ("full", 2)
    assert full.json()["detail"]["n"] == 5

    # Two sessions go back to Backlog: n = 3 → cap 1, the list holds 2.
    for game in games[3:]:
        app_client.patch(
            f"/api/sessions/{game['sessions'][0]['id']}",
            json={"status": "backlog", "finish_date": None, "finish_precision": "unknown"},
        ).raise_for_status()
    state = app_client.get("/api/hall-of-fame").json()
    shrunk = period_of(state, "2024")
    assert (shrunk["n"], shrunk["cap"], shrunk["over_cap"]) == (3, 1, True)
    assert [i["title"] for i in shrunk["items"]] == ["G0", "G1"]
    blocked = heart(app_client, games[2]["sessions"][0]["id"])
    assert blocked.json()["detail"]["reason"] == "over_cap"

    assert set_caps(app_client, step=1).status_code == 200  # cap = n = 3 at once
    state = app_client.get("/api/hall-of-fame").json()
    assert (period_of(state, "2024")["cap"], period_of(state, "2024")["over_cap"]) == (3, False)
    assert heart(app_client, games[2]["sessions"][0]["id"]).status_code == 200


def test_a_second_session_of_an_entry_moves_its_heart(app_client: TestClient) -> None:
    assert set_caps(app_client, step=1).status_code == 200
    first = finished_in(app_client, "Replayed", "2024-02-01")
    other = finished_in(app_client, "Other", "2024-03-01")
    replay = app_client.post(f"/api/entries/{first['id']}/sessions", json={}).json()
    replay_id = replay["sessions"][-1]["id"]
    app_client.patch(
        f"/api/sessions/{replay_id}", json={"status": "finished", "finish_date": "2024-09-01"}
    ).raise_for_status()
    assert heart(app_client, other["sessions"][0]["id"]).status_code == 200
    assert heart(app_client, first["sessions"][0]["id"]).status_code == 200

    moved = heart(app_client, replay_id)
    assert moved.status_code == 200
    period = period_of(moved.json(), "2024")
    assert [(i["title"], i["session_id"], i["position"]) for i in period["items"]] == [
        ("Other", other["sessions"][0]["id"], 0),
        ("Replayed", replay_id, 1),
    ]
    assert period["n"] == 2  # the replay counts once


def test_settings_validate_the_period_caps(app_client: TestClient) -> None:
    assert set_caps(app_client, step=0).status_code == 422
    assert set_caps(app_client, low=0).status_code == 422
    assert set_caps(app_client, low=5, high=4).status_code == 422
    assert set_caps(app_client, low=4, high=4).status_code == 200


def test_an_old_fixed_period_cap_is_ignored(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    """A Settings override from before stage 45 ({all_time, period}) keeps its 🏆 cap and
    takes the media.toml ❤️ defaults."""
    from mediary.preferences.models import AppSetting

    with sessions.begin() as db:
        value = {"title_first": "original", "hof_caps": {"game": {"all_time": 5, "period": 3}}}
        db.add(AppSetting(key="preferences", value=value))
    caps = app_client.get("/api/settings").json()["hof_caps"]["game"]
    assert caps == {"all_time": 5, "period_step": 4, "period_min": 1, "period_max": 10}


def test_a_favourite_only_names_its_sessions_own_period(app_client: TestClient) -> None:
    """Stage 51: a `period_id` other than the session's PERIOD is refused (ADR-0025)."""
    entry = finished_in_2024(app_client, "Only 2024")
    finished_in_2024(app_client, "Other")
    session_id = entry["sessions"][0]["id"]
    other = add_game(app_client, "In 2025")
    app_client.patch(
        f"/api/sessions/{other['sessions'][0]['id']}",
        json={"status": "finished", "finish_date": "2025-03-01"},
    )
    periods = {p["name"]: p["id"] for p in app_client.get("/api/periods").json()}

    wrong = app_client.post(
        "/api/hall-of-fame/period-favourites",
        json={"session_id": session_id, "period_id": periods["2025"]},
    )
    assert wrong.status_code == 422
    right = app_client.post(
        "/api/hall-of-fame/period-favourites",
        json={"session_id": session_id, "period_id": periods["2024"]},
    )
    assert right.status_code == 200


def test_removing_the_heart_that_held_a_year_prunes_it(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    """Stage 51: a yearly PERIOD kept only by a ❤️ (an imported Backlog row's) goes with it."""
    entry = add_game(app_client, "Imported backlog heart")
    session_id = uuid.UUID(entry["sessions"][0]["id"])
    with sessions.begin() as db:
        period = yearly_period(2019)
        db.add(period)
        db.flush()
        db.add(PeriodFavourite(period=period, medium="game", session_id=session_id, position=0))
        period_id = str(period.id)
    assert "2019" in {p["name"] for p in app_client.get("/api/periods").json()}

    gone = app_client.delete(f"/api/hall-of-fame/period-favourites/{period_id}/{session_id}")

    assert gone.status_code == 200
    assert "2019" not in {p["name"] for p in app_client.get("/api/periods").json()}
