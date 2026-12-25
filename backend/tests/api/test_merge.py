"""K.10: merging a duplicate ENTRY into another."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mediary.imports.review import ImportReviewItem, ReviewKind, ReviewState
from mediary.imports.steam_owned import merge_target
from mediary.library.models import Entry
from tests.api.test_entries import add_game, platform_id
from tests.api.test_hall_of_fame import set_caps


def _finish(client: TestClient, session_id: str, finished: str, **more: Any) -> None:
    client.patch(
        f"/api/sessions/{session_id}",
        json={"status": "finished", "finish_date": finished, "finish_precision": "day", **more},
    ).raise_for_status()


def test_merge_moves_everything_and_deletes_the_duplicate(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    """The Witcher III duplicate folds into The Witcher 3 (shared steam:292030 case)."""
    kept = add_game(
        app_client, "The Witcher 3: Wild Hunt", external_ids={"steam": "292030"}, priority=3
    )
    duplicate = add_game(
        app_client,
        "The Witcher III: The Wild Hunt",
        release_date="2015-05-19",
        polish_title="Wiedźmin 3: Dziki Gon",
        external_ids={"steam": "999", "wikidata": "Q18120926"},
    )
    _finish(app_client, duplicate["sessions"][0]["id"], "2016-03-01", quality=5, enjoyment=4.5)
    pc = platform_id(sessions)
    for entry in (kept, duplicate):
        app_client.post(
            f"/api/entries/{entry['id']}/copies", json={"platform_id": pc, "format": "digital"}
        ).raise_for_status()
    app_client.post("/api/hall-of-fame/all-time", json={"entry_id": duplicate["id"]})

    response = app_client.post(
        f"/api/entries/{duplicate['id']}/merge", json={"target_entry_id": kept["id"]}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    merged = body["entry"]
    # The kept entry's untouched Backlog session is dropped; the played one moved over.
    [session] = merged["sessions"]
    assert (session["status"], session["quality"], session["period_name"]) == (
        "finished",
        5,
        "2016",
    )
    ids = {e["source"]: e["value"] for e in merged["work"]["external_ids"]}
    assert ids == {"steam": "292030", "wikidata": "Q18120926"}  # the kept Steam ID wins
    assert merged["work"]["polish_title"] == "Wiedźmin 3: Dziki Gon"
    assert merged["priority"] == 3
    assert len(merged["copies"]) == 1  # same platform + format: not doubled
    assert merged["hof"]["all_time"] is True
    assert body["kept"] == ["steam ID 292030"]
    assert body["moved"]["sessions"] == 1
    assert app_client.get(f"/api/entries/{duplicate['id']}").status_code == 404
    titles = [
        item["title"]
        for group in app_client.get("/api/library", params={"medium": "game"}).json()["groups"]
        for item in group["items"]
    ]
    assert titles == ["The Witcher 3: Wild Hunt"]


def test_both_played_keeps_both_sessions_and_one_favourite_per_period(
    app_client: TestClient,
) -> None:
    set_caps(app_client, step=1).raise_for_status()  # two played in 2024: cap 2
    kept = add_game(app_client, "Hades")
    duplicate = add_game(app_client, "Hades (copy)", force=True)
    _finish(app_client, kept["sessions"][0]["id"], "2024-02-01")
    _finish(app_client, duplicate["sessions"][0]["id"], "2024-06-01")
    for entry in (kept, duplicate):
        app_client.post(
            "/api/hall-of-fame/period-favourites",
            json={"session_id": entry["sessions"][0]["id"]},
        ).raise_for_status()

    merged = app_client.post(
        f"/api/entries/{duplicate['id']}/merge", json={"target_entry_id": kept["id"]}
    ).json()["entry"]

    assert len(merged["sessions"]) == 2
    favourites = merged["hof"]["period_favourites"]
    assert [f["period_name"] for f in favourites] == ["2024"]
    hof = app_client.get("/api/hall-of-fame", params={"medium": "game"}).json()
    assert [len(period["items"]) for period in hof["periods"]] == [1]


def test_merge_refuses_itself(app_client: TestClient) -> None:
    entry = add_game(app_client, "Celeste")
    response = app_client.post(
        f"/api/entries/{entry['id']}/merge", json={"target_entry_id": entry["id"]}
    )
    assert response.status_code == 422
    missing = "00000000-0000-0000-0000-000000000000"
    response = app_client.post(
        f"/api/entries/{entry['id']}/merge", json={"target_entry_id": missing}
    )
    assert response.status_code == 404


def test_merge_repoints_review_items_at_the_kept_work(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    """K.16: a Steam review pick that names the duplicate's WORK names the kept WORK after a
    merge, so the next Steam run doesn't warn 'the game picked in review is not in the
    library'."""
    kept = add_game(app_client, "Portal 2")
    duplicate = add_game(app_client, "Portal II", force=True)
    with sessions.begin() as db:
        gone_work = db.get(Entry, uuid.UUID(duplicate["id"])).work_id  # type: ignore[union-attr]
        kept_work = db.get(Entry, uuid.UUID(kept["id"])).work_id  # type: ignore[union-attr]
        gone, other = str(gone_work), str(uuid.uuid4())
        db.add(
            ImportReviewItem(
                importer="steam_owned",
                kind=ReviewKind.MATCH,
                source_key="620",
                title="Portal 2",
                payload={"work_id": gone},
                candidates=[
                    {"source": "library", "source_id": gone, "work_id": gone},
                    {"source": "library", "source_id": other, "work_id": other},
                ],
                state=ReviewState.PICKED,
                choice={"source": "library", "source_id": gone, "work_id": gone},
            )
        )

    app_client.post(
        f"/api/entries/{duplicate['id']}/merge", json={"target_entry_id": kept["id"]}
    ).raise_for_status()

    with sessions.begin() as db:
        item = db.scalars(select(ImportReviewItem)).one()
        assert item.choice == {
            "source": "library",
            "source_id": str(kept_work),
            "work_id": str(kept_work),
        }
        assert [c["work_id"] for c in item.candidates] == [str(kept_work), other]
        assert item.payload == {"work_id": gone}  # what the importer created is history
        index = {("steam", "620"): kept_work}
        assert merge_target(item.choice, index, kept_work) is None  # no merge, no warning
