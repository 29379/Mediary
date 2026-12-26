"""TIER LIST / RANKING routes: CRUD, placement and move persistence, candidates, PNG export."""

import io
import uuid
from typing import Any

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session, sessionmaker

from mediary.config import Settings
from mediary.covers.enums import CropMethod
from mediary.covers.models import Cover
from mediary.covers.storage import CoverStore
from mediary.library.enums import Medium, Status
from mediary.library.media import load_media_settings
from mediary.library.models import EntrySession, Period
from tests.api.test_entries import add_game

BASE = "/api/tier-lists"


def _create(client: TestClient, **fields: Any) -> dict[str, Any]:
    response = client.post(BASE, json={"name": "Best games", "medium": "game", **fields})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _place(
    client: TestClient, list_id: str, entry_id: str, tier_id: str | None, position: int | None
) -> dict[str, Any]:
    body: dict[str, Any] = {"tier_id": tier_id}
    if position is not None:
        body["position"] = position
    response = client.put(f"{BASE}/{list_id}/placements/{entry_id}", json=body)
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def _layout(body: dict[str, Any]) -> dict[str, list[str]]:
    labels = {tier["id"]: tier["label"] for tier in body["tiers"]}
    layout: dict[str, list[str]] = {tier["label"]: [] for tier in body["tiers"]}
    for item in body["placements"]:
        layout.setdefault(labels.get(item["tier_id"], "-"), []).append(item["title"])
    return layout


def test_crud_and_default_tiers(app_client: TestClient) -> None:
    created = _create(app_client)
    assert [t["label"] for t in created["tiers"]] == ["S", "A", "B", "C", "D", "F"]
    assert created["kind"] == "tier_list" and created["placements"] == []
    list_id = created["id"]

    patched = app_client.patch(
        f"{BASE}/{list_id}", json={"name": "Favourites", "scope": {"statuses": ["finished"]}}
    ).json()
    assert (patched["name"], patched["scope"]["statuses"]) == ("Favourites", ["finished"])
    assert [s["name"] for s in app_client.get(BASE, params={"medium": "game"}).json()] == [
        "Favourites"
    ]
    assert app_client.get(BASE, params={"medium": "film"}).json() == []

    custom = _create(app_client, tiers=[{"label": "Yes", "colour": "#00ff00"}])
    assert [t["label"] for t in custom["tiers"]] == ["Yes"]
    bad_colour = {"name": "X", "medium": "game", "tiers": [{"label": "S", "colour": "red"}]}
    assert app_client.post(BASE, json=bad_colour).status_code == 422
    assert (
        app_client.post(
            BASE,
            json={
                "name": "R",
                "medium": "game",
                "kind": "ranking",
                "tiers": [{"label": "S", "colour": "#ffffff"}],
            },
        ).status_code
        == 422
    )

    assert app_client.delete(f"{BASE}/{list_id}").status_code == 204
    assert app_client.get(f"{BASE}/{list_id}").status_code == 404


def test_place_and_move_persist(app_client: TestClient) -> None:
    created = _create(app_client)
    list_id = created["id"]
    s_tier, a_tier = created["tiers"][0]["id"], created["tiers"][1]["id"]
    games = {
        title: add_game(app_client, title)["id"]
        for title in ("Celeste", "Hades", "Inside", "Limbo")
    }

    _place(app_client, list_id, games["Celeste"], s_tier, None)
    _place(app_client, list_id, games["Hades"], s_tier, None)
    _place(app_client, list_id, games["Inside"], s_tier, 0)
    _place(app_client, list_id, games["Limbo"], a_tier, None)
    # move within a tier, then between tiers
    _place(app_client, list_id, games["Hades"], s_tier, 0)
    body = _place(app_client, list_id, games["Inside"], a_tier, 0)
    assert _layout(body)["S"] == ["Hades", "Celeste"]
    assert _layout(body)["A"] == ["Inside", "Limbo"]

    stored = app_client.get(f"{BASE}/{list_id}").json()
    assert _layout(stored) == _layout(body)
    positions = [(p["title"], p["position"]) for p in stored["placements"]]
    assert positions == [("Hades", 0), ("Celeste", 1), ("Inside", 0), ("Limbo", 1)]
    assert stored["placements"][0]["generated"] is True  # no cover → a TITLE TILE URL
    assert stored["placements"][0]["tile_url"].startswith("/api/covers/title-tile?")

    # take one off, delete a tier (its tiles go back to the tray), reorder tiers
    removed = app_client.delete(f"{BASE}/{list_id}/placements/{games['Celeste']}").json()
    assert _layout(removed)["S"] == ["Hades"]
    assert app_client.delete(f"{BASE}/{list_id}/placements/{games['Celeste']}").status_code == 404
    after = app_client.delete(f"{BASE}/{list_id}/tiers/{a_tier}").json()
    assert [t["label"] for t in after["tiers"]] == ["S", "B", "C", "D", "F"]
    assert [p["title"] for p in after["placements"]] == ["Hades"]
    tray = [c["title"] for c in app_client.get(f"{BASE}/{list_id}/candidates").json()]
    assert tray == ["Celeste", "Inside", "Limbo"]

    order = [t["id"] for t in after["tiers"]][::-1]
    reordered = app_client.put(f"{BASE}/{list_id}/tiers/order", json={"tier_ids": order}).json()
    assert [t["label"] for t in reordered["tiers"]] == ["F", "D", "C", "B", "S"]
    assert (
        app_client.put(f"{BASE}/{list_id}/tiers/order", json={"tier_ids": order[:2]}).status_code
        == 422
    )
    added = app_client.post(f"{BASE}/{list_id}/tiers", json={"label": "New", "colour": "#123456"})
    assert added.status_code == 201
    renamed = app_client.patch(
        f"{BASE}/{list_id}/tiers/{s_tier}", json={"label": "Top", "colour": "#abcdef"}
    ).json()
    assert [(t["label"], t["position"]) for t in renamed["tiers"]][-2:] == [("Top", 4), ("New", 5)]

    # deleting the entry takes it off the list
    assert app_client.delete(f"/api/entries/{games['Hades']}").status_code == 200
    assert app_client.get(f"{BASE}/{list_id}").json()["placements"] == []


def test_invalid_placements(app_client: TestClient) -> None:
    tier_list = _create(app_client)
    ranking = _create(app_client, name="Top", kind="ranking")
    game = add_game(app_client, "Celeste")["id"]
    film = app_client.post("/api/entries", json={"medium": "film", "title": "Alien"}).json()["id"]
    url = f"{BASE}/{tier_list['id']}/placements"
    assert app_client.put(f"{url}/{game}", json={"tier_id": None}).status_code == 422
    assert app_client.put(f"{url}/{game}", json={"tier_id": str(uuid.uuid4())}).status_code == 422
    tier = tier_list["tiers"][0]["id"]
    assert app_client.put(f"{url}/{film}", json={"tier_id": tier}).status_code == 422
    assert app_client.put(f"{url}/{uuid.uuid4()}", json={"tier_id": tier}).status_code == 422
    rank_url = f"{BASE}/{ranking['id']}"
    assert (
        app_client.put(f"{rank_url}/placements/{game}", json={"tier_id": tier}).status_code == 422
    )
    assert (
        app_client.post(f"{rank_url}/tiers", json={"label": "S", "colour": "#ffffff"}).status_code
        == 422
    )


def test_ranking_order(app_client: TestClient) -> None:
    ranking = _create(app_client, name="Top", kind="ranking")
    assert ranking["tiers"] == []
    ids = {t: add_game(app_client, t)["id"] for t in ("Celeste", "Hades", "Inside")}
    for title in ("Celeste", "Hades", "Inside"):
        _place(app_client, ranking["id"], ids[title], None, None)
    body = _place(app_client, ranking["id"], ids["Inside"], None, 0)
    assert [(p["title"], p["position"], p["tier_id"]) for p in body["placements"]] == [
        ("Inside", 0, None),
        ("Celeste", 1, None),
        ("Hades", 2, None),
    ]


def test_candidates_follow_the_scope(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    played = add_game(app_client, "Hades", release_date="2020-09-17")
    old = add_game(app_client, "Limbo", release_date="2010-07-21")
    add_game(app_client, "Celeste", release_date="2018-01-25")  # stays in the backlog
    with sessions.begin() as db:
        period = Period(name="2024")
        db.add(period)
        db.flush()
        for entry in (played, old):
            session = db.get(EntrySession, uuid.UUID(entry["sessions"][0]["id"]))
            assert session is not None
            session.status = Status.FINISHED
            session.period_id = period.id
        period_id = str(period.id)

    def titles(scope: dict[str, Any]) -> list[str]:
        tier_list = _create(app_client, scope=scope)
        return [c["title"] for c in app_client.get(f"{BASE}/{tier_list['id']}/candidates").json()]

    assert titles({}) == ["Celeste", "Hades", "Limbo"]
    assert titles({"statuses": ["finished"]}) == ["Hades", "Limbo"]
    assert titles({"period_id": period_id}) == ["Hades", "Limbo"]
    assert titles({"statuses": ["finished"], "release_year_from": 2015}) == ["Hades"]
    assert titles({"release_year_to": 2018}) == ["Celeste", "Limbo"]
    bad = {
        "name": "X",
        "medium": "game",
        "scope": {"release_year_from": 2020, "release_year_to": 2019},
    }
    assert app_client.post(BASE, json=bad).status_code == 422


def test_png_export(
    app_client: TestClient, sessions: sessionmaker[Session], settings: Settings
) -> None:
    tier_list = _create(app_client)
    s_tier = tier_list["tiers"][0]["id"]
    games = [add_game(app_client, f"Game {n}")["id"] for n in range(5)]
    for game in games:
        _place(app_client, tier_list["id"], game, s_tier, None)

    # the first game has a real cover: a solid green tile derivative
    sizes = load_media_settings()[Medium.GAME].cover_sizes
    green = Image.new("RGB", (960, 720), (0, 160, 0))
    key = CoverStore.for_data_dir(settings.data_dir).write_derivatives(
        green, (0, 0, 960, 720), sizes
    )
    with sessions.begin() as db:
        db.add(
            Cover(
                entry_id=uuid.UUID(games[0]),
                source="upload",
                original_hash="a" * 64,
                original_file="a.png",
                width=960,
                height=720,
                method=CropMethod.MANUAL,
                derivative_key=key,
                current=True,
            )
        )
    assert app_client.get(f"{BASE}/{tier_list['id']}").json()["placements"][0]["generated"] is False

    response = app_client.post(f"{BASE}/{tier_list['id']}/export")
    assert response.status_code == 202
    app_client.app.state.jobs.wait_idle()  # type: ignore[attr-defined]
    job = app_client.get(f"/api/jobs/{response.json()['job_id']}").json()
    assert job["status"] == "succeeded", job
    result = job["result"]
    assert result["name"].startswith("tierlist-best-games-") and result["name"].endswith(".png")
    assert (settings.data_dir / "exports" / result["name"]).is_file()

    listed = app_client.get(f"{BASE}/exports").json()
    assert [item["name"] for item in listed] == [result["name"]]
    download = app_client.get(result["url"])
    assert download.status_code == 200 and download.headers["content-type"] == "image/png"
    with Image.open(io.BytesIO(download.content)) as image:
        # 6 default tiers, 5 tiles in S (4 per line → 2 lines): 64 + 372 + 5 x (4 + 188)
        assert image.size == (1200, 64 + 372 + 5 * 192)
        # the first tile is the green cover; the others are TITLE TILES
        red, green_value, blue = image.convert("RGB").getpixel((164 + 120, 68 + 90))  # type: ignore[misc]
        assert red < 10 and abs(green_value - 160) < 10 and blue < 10
    assert app_client.get(f"{BASE}/exports/mediary.db").status_code == 404
    assert app_client.get(f"{BASE}/exports/nothing.png").status_code == 404
    assert app_client.post(f"{BASE}/{uuid.uuid4()}/export").status_code == 404
