"""Named DASHBOARDS (stage 39): /api/dashboards/saved CRUD and the widget PLATFORM filter."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from mediary.library.enums import CopyFormat, Medium, PlatformKind
from mediary.library.models import Copy, Entry, EntrySession, Platform
from tests.dashboards.library_seed import Seeded, seed_library


@pytest.fixture
def platforms(sessions: sessionmaker[Session]) -> dict[str, str]:
    with sessions.begin() as db:
        made = {
            "Switch": Platform(name="Switch", media=["game"], format=CopyFormat.PHYSICAL),
            "PC": Platform(name="PC", media=["game"], format=CopyFormat.PHYSICAL),
            "Blu-ray": Platform(name="Blu-ray", media=["film", "tv"], format=CopyFormat.PHYSICAL),
            "Console": Platform(
                name="Console", media=["game"], kind=PlatformKind.HARDWARE, format=None
            ),
        }
        db.add_all(made.values())
        db.flush()
        return {name: str(p.id) for name, p in made.items()}


@pytest.fixture
def seeded(sessions: sessionmaker[Session]) -> Seeded:
    with sessions.begin() as db:
        return seed_library(db)


def _three_widgets(platforms: dict[str, str]) -> list[dict[str, Any]]:
    return [
        {"kind": "counts", "medium": "game", "title": "Games", "width": "full"},
        {"kind": "scatter", "medium": "film", "width": "half"},
        {
            "kind": "distributions",
            "medium": "game",
            "platform_id": platforms["Switch"],
            "title": "On Switch",
            "width": "half",
        },
    ]


def test_round_trip_keeps_order_and_widths(
    app_client: TestClient, platforms: dict[str, str]
) -> None:
    widgets = _three_widgets(platforms)
    made = app_client.post("/api/dashboards/saved", json={"name": "Mine", "widgets": widgets})
    assert made.status_code == 201, made.text
    dashboard_id = made.json()["id"]
    got = app_client.get(f"/api/dashboards/saved/{dashboard_id}").json()
    expected = [{"platform_id": None, "title": None, **w} for w in widgets]
    assert got["widgets"] == expected
    assert [d["name"] for d in app_client.get("/api/dashboards/saved").json()] == ["Mine"]

    reordered = [widgets[2], widgets[0]]
    put = app_client.put(
        f"/api/dashboards/saved/{dashboard_id}", json={"name": "Renamed", "widgets": reordered}
    )
    assert put.status_code == 200, put.text
    got = app_client.get(f"/api/dashboards/saved/{dashboard_id}").json()
    assert got["name"] == "Renamed"
    assert [w["kind"] for w in got["widgets"]] == ["distributions", "counts"]

    assert app_client.delete(f"/api/dashboards/saved/{dashboard_id}").status_code == 204
    assert app_client.get(f"/api/dashboards/saved/{dashboard_id}").status_code == 404


@pytest.mark.parametrize(
    "widget",
    [
        {"kind": "pie", "medium": "game"},
        {"kind": "counts", "medium": "comic"},
        {"kind": "counts", "medium": "game", "width": "third"},
        {"kind": "counts", "medium": "game", "colour": "red"},
        {"kind": "counts", "medium": "game", "title": "x" * 81},
    ],
)
def test_invalid_widget_is_422(app_client: TestClient, widget: dict[str, Any]) -> None:
    response = app_client.post("/api/dashboards/saved", json={"name": "Bad", "widgets": [widget]})
    assert response.status_code == 422


def test_platform_must_exist_fit_the_medium_and_be_a_platform(
    app_client: TestClient, platforms: dict[str, str]
) -> None:
    def post(widget: dict[str, Any]) -> int:
        body = {"name": "P", "widgets": [widget]}
        return app_client.post("/api/dashboards/saved", json=body).status_code

    assert post({"kind": "counts", "medium": "film", "platform_id": platforms["Switch"]}) == 422
    assert post({"kind": "counts", "medium": "game", "platform_id": platforms["Console"]}) == 422
    missing = "00000000-0000-4000-8000-000000000000"
    assert post({"kind": "counts", "medium": "game", "platform_id": missing}) == 422
    assert post({"kind": "counts", "medium": "film", "platform_id": platforms["Blu-ray"]}) == 201


def test_duplicate_name_is_409(app_client: TestClient) -> None:
    assert app_client.post("/api/dashboards/saved", json={"name": "A"}).status_code == 201
    assert app_client.post("/api/dashboards/saved", json={"name": "A"}).status_code == 409


def test_platform_filter_counts_sessions_on_it(
    app_client: TestClient,
    sessions: sessionmaker[Session],
    seeded: Seeded,
    platforms: dict[str, str],
) -> None:
    """Alpha was played on Switch; Charlie names no PLATFORM but has a Switch COPY; Golf was
    played on PC. Only Alpha and Charlie count under Switch."""
    import uuid

    switch, pc = uuid.UUID(platforms["Switch"]), uuid.UUID(platforms["PC"])
    with sessions.begin() as db:
        alpha = db.get(EntrySession, seeded.sessions["Alpha"])
        golf = db.get(EntrySession, seeded.sessions["Golf"])
        assert alpha is not None and golf is not None
        alpha.platform_id = switch
        golf.platform_id = pc
        charlie = db.get(Entry, seeded.entries["Charlie"])
        assert charlie is not None
        db.add(Copy(entry_id=charlie.id, platform_id=switch, format=CopyFormat.PHYSICAL))

    response = app_client.get(
        "/api/dashboards/widgets/scatter",
        params={"medium": Medium.GAME.value, "period": "2025", "platform_id": str(switch)},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["platform_id"] == str(switch)
    assert sorted(p["title"] for p in body["points"]) == ["Alpha"]  # Charlie is UNSPLIT
    assert body["excluded_unsplit"] == 1
    counts = app_client.get(
        "/api/dashboards/widgets/counts", params={"platform_id": str(switch)}
    ).json()
    assert [(r["label"], r["total"]) for r in counts["rows"]] == [("2025", 2)]

    other = app_client.get(
        "/api/dashboards/widgets/counts", params={"medium": "film", "platform_id": str(switch)}
    )
    assert other.status_code == 422
