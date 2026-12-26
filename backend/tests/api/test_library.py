"""GET /api/library (policy choice, covers, titles) and its fixed query count; reference data."""

import uuid
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session, sessionmaker

from mediary.covers.enums import CropMethod
from mediary.covers.models import Cover
from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.library.enums import DatePrecision, Medium, Status
from mediary.library.listing import load_library
from mediary.library.models import Copy, Entry, EntrySession, Period, Platform, Tag, Work
from mediary.views.service import seed_policies
from tests.api.test_entries import add_game, library_titles

POLICY = {
    "groups": [{"key": "everything", "label": "Everything"}],
    "sort": [{"key": "title", "descending": True}],
    "weights": {"length": 0.05, "priority": 1.5, "owned": 0},
}


def test_default_groups_breakdown_and_title_tile(app_client: TestClient) -> None:
    add_game(app_client, "Known", length=8, priority=1)
    add_game(app_client, "Unknown length", priority=4)
    add_game(app_client, "Future", release_date=None)
    body = app_client.get("/api/library", params={"medium": "game"}).json()
    assert body["policy_id"] is None  # nothing seeded: the built-in default
    assert body["policy_name"] == "Library order"
    assert body["total"] == 3
    groups = {g["key"]: g for g in body["groups"]}
    assert groups["unreleased"]["count"] == 1
    assert groups["unreleased"]["items"][0]["unreleased"] is True
    known, unknown = groups["backlog"]["items"]
    assert known["breakdown"]["total"] == 1.9  # the sheet's Silent Hill row
    assert unknown["breakdown"]["length_estimated"] is True
    assert known["cover"]["generated"] is True
    assert "title=Known" in known["cover"]["thumb"] and "year=2020" in known["cover"]["thumb"]
    assert app_client.get(known["cover"]["thumb"]).status_code == 200


def test_default_order_puts_in_progress_first_and_hof_entries_in_their_status_group(
    app_client: TestClient,
) -> None:
    """S9.1 / S12.4: 🏆 / ❤️ entries are no longer grouped apart, so a status change moves them."""
    playing = add_game(app_client, "Playing")
    star = add_game(app_client, "Star")
    add_game(app_client, "Waiting")
    for entry, status in [(playing, "in_progress"), (star, "finished")]:
        app_client.patch(
            f"/api/sessions/{entry['sessions'][0]['id']}", json={"status": status}
        ).raise_for_status()
    app_client.post("/api/hall-of-fame/all-time", json={"entry_id": star["id"]}).raise_for_status()

    assert library_titles(app_client) == {
        "in_progress": ["Playing"],
        "backlog": ["Waiting"],
        "finished": ["Star"],
    }
    assert list(library_titles(app_client)) == ["in_progress", "backlog", "finished"]

    app_client.patch(f"/api/sessions/{star['sessions'][0]['id']}", json={"status": "dropped"})
    assert library_titles(app_client)["dropped"] == ["Star"]


def test_policy_view_and_unknown_ids(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    with sessions.begin() as db:
        seed_policies(db)
    for title in ("B", "A", "C"):
        add_game(app_client, title)
    seeded = app_client.get("/api/library", params={"medium": "game"}).json()
    assert seeded["policy_id"] is not None

    policy = app_client.post("/api/sort-policies", json={"name": "Z-A", "config": POLICY}).json()
    by_policy = app_client.get("/api/library", params={"policy": policy["id"]}).json()
    assert [i["title"] for i in by_policy["groups"][0]["items"]] == ["C", "B", "A"]

    view = app_client.post(
        "/api/views", json={"name": "Mine", "medium": "game", "policy_id": policy["id"]}
    ).json()
    by_view = app_client.get("/api/library", params={"view": view["id"]}).json()
    assert by_view["medium"] is None
    assert by_view["policy_name"] == "Z-A"

    missing = str(uuid.uuid4())
    assert app_client.get("/api/library", params={"view": missing}).status_code == 404
    assert app_client.get("/api/library", params={"policy": missing}).status_code == 404


def test_title_preference_current_cover_and_note(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    entry = add_game(app_client, "The Witcher 3", polish_title="Wiedźmin 3")
    session_id = entry["sessions"][0]["id"]
    app_client.patch(f"/api/sessions/{session_id}", json={"note": "  long\n" + "x" * 300})
    with sessions.begin() as db:
        db.add(
            Cover(
                entry_id=uuid.UUID(entry["id"]),
                source="upload",
                original_hash="a" * 64,
                original_file="a.png",
                width=4,
                height=3,
                method=CropMethod.MANUAL,
                derivative_key="b" * 64,
                current=True,
            )
        )
    [item] = app_client.get("/api/library").json()["groups"][0]["items"]
    assert item["title"] == "The Witcher 3"
    assert item["cover"] == {
        "thumb": f"/api/covers/files/thumb/{'b' * 64}.webp",
        "tile": f"/api/covers/files/tile/{'b' * 64}.webp",
        "generated": False,
    }
    assert item["note_excerpt"].startswith("long x")
    assert len(item["note_excerpt"]) == 140

    settings = app_client.put("/api/settings", json={"title_first": "polish"}).json()
    assert settings["hof_caps"]["game"] == {
        "all_time": 10,
        "period_step": 4,
        "period_min": 1,
        "period_max": 10,
    }
    assert library_titles(app_client)["backlog"] == ["Wiedźmin 3"]
    assert app_client.get(f"/api/entries/{entry['id']}").json()["work"]["title"] == "Wiedźmin 3"
    assert app_client.put("/api/settings", json={"title_first": "klingon"}).status_code == 422


def test_settings_defaults(app_client: TestClient) -> None:
    settings = app_client.get("/api/settings").json()
    assert settings["title_first"] == "original"
    assert set(settings["hof_caps"]) == {m.value for m in Medium}


def test_periods_are_listed_undated_first(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    with sessions.begin() as db:
        db.add_all(
            [
                Period(name="2023", start_date=date(2023, 1, 1), end_date=date(2023, 12, 31)),
                Period(name="Childhood"),
                Period(name="2022-2024", start_date=date(2022, 1, 1), end_date=date(2024, 12, 31)),
            ]
        )
    assert [p["name"] for p in app_client.get("/api/periods").json()] == [
        "Childhood",
        "2022-2024",
        "2023",
    ]


def _add_rich_games(db: Session, count: int, offset: int) -> None:
    """Games with everything the list loads: sessions, platform, copy, tag, cover, HoF."""
    platform = Platform(name=f"P{offset}")
    period = Period(name=f"Period {offset}")
    tag = Tag(name=f"tag {offset}")
    for number in range(offset, offset + count):
        work = Work(
            medium=Medium.GAME,
            original_title=f"Game {number}",
            release_date=date(2020, 1, 1),
            release_precision=DatePrecision.YEAR,
            length=float(number),
        )
        first = EntrySession(sequence=1, status=Status.FINISHED, quality=8, platform=platform)
        second = EntrySession(sequence=2, status=Status.BACKLOG, note="again", platform=platform)
        entry = Entry(work=work, priority=5, sessions=[first, second], tags=[tag])
        entry.copies.append(Copy(platform=platform, format="digital"))
        db.add(entry)
        db.flush()
        db.add(
            Cover(
                entry_id=entry.id,
                source="upload",
                original_hash=f"{number:064d}",
                original_file="x.png",
                width=4,
                height=3,
                method=CropMethod.MANUAL,
                derivative_key=f"{number:064d}",
                current=True,
            )
        )
        if number % 2:
            db.add(AllTimeItem(medium=Medium.GAME, entry=entry, position=number))
        else:
            db.add(
                PeriodFavourite(period=period, medium=Medium.GAME, session=first, position=number)
            )


def _count_queries(sessions: sessionmaker[Session]) -> int:
    engine = sessions.kw["bind"]
    statements: list[str] = []

    def record(*args: object) -> None:
        statements.append(str(args[2]))

    event.listen(engine, "before_cursor_execute", record)
    try:
        with sessions() as db:
            library = load_library(db, medium=Medium.GAME)
            assert sum(len(g.items) for g in library.groups) > 0
    finally:
        event.remove(engine, "before_cursor_execute", record)
    return len(statements)


def test_library_query_count_does_not_grow(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as db:
        seed_policies(db)
        _add_rich_games(db, 3, 0)
    small = _count_queries(sessions)
    with sessions.begin() as db:
        _add_rich_games(db, 30, 100)
    large = _count_queries(sessions)
    assert small == large
    assert large <= 15


def _play(client: TestClient, session_id: str, period_id: str | None, status: str) -> None:
    body: dict[str, str | None] = {"status": status}
    if period_id is not None:
        body["period_id"] = period_id
    response = client.patch(f"/api/sessions/{session_id}", json=body)
    assert response.status_code == 200, response.text


def test_period_filter_keeps_the_backlog_unplaced_entries_and_scores(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    """ADR-0022: a PERIOD shows its entries, the Backlog and entries with no PERIOD at all."""
    with sessions.begin() as db:
        y2022, y2023 = Period(name="2022"), Period(name="2023")
        db.add_all([y2022, y2023])
        db.flush()
        p2022, p2023 = str(y2022.id), str(y2023.id)
    played_2023 = add_game(app_client, "Played 2023", length=10)
    played_2022 = add_game(app_client, "Played 2022", length=100)
    both = add_game(app_client, "Both years", length=20)
    replay = add_game(app_client, "Replay queued", length=30)
    untidied = add_game(app_client, "Untidied", length=40)
    add_game(app_client, "Waiting", length=50)
    add_game(app_client, "No length")
    _play(app_client, played_2023["sessions"][0]["id"], p2023, "finished")
    _play(app_client, played_2022["sessions"][0]["id"], p2022, "dropped")
    _play(app_client, both["sessions"][0]["id"], p2022, "finished")
    added = app_client.post(f"/api/entries/{both['id']}/sessions").json()["sessions"]
    [second] = [s for s in added if s["id"] != both["sessions"][0]["id"]]
    _play(app_client, second["id"], p2023, "finished")
    _play(app_client, replay["sessions"][0]["id"], p2022, "finished")
    app_client.post(f"/api/entries/{replay['id']}/sessions").raise_for_status()
    _play(app_client, untidied["sessions"][0]["id"], None, "in_progress")

    def titles(period: str | None) -> dict[str, list[str]]:
        params = {"medium": "game"} | ({} if period is None else {"period": period})
        body = app_client.get("/api/library", params=params).json()
        assert body["total"] == sum(len(g["items"]) for g in body["groups"])
        return {g["key"]: sorted(i["title"] for i in g["items"]) for g in body["groups"]}

    everything = titles(None)
    assert sum(len(t) for t in everything.values()) == 7
    assert titles(p2023) == {
        "in_progress": ["Untidied"],
        "backlog": ["No length", "Replay queued", "Waiting"],
        "finished": ["Both years", "Played 2023"],
    }
    assert titles(p2022) == {  # the replay's 2022 SESSION is Finished (ADR-0027)
        "in_progress": ["Untidied"],
        "backlog": ["No length", "Waiting"],
        "finished": ["Both years", "Replay queued"],
        "dropped": ["Played 2022"],
    }

    def scores(period: str | None) -> dict[str, float]:
        params = {"medium": "game"} | ({} if period is None else {"period": period})
        groups = app_client.get("/api/library", params=params).json()["groups"]
        return {i["title"]: i["breakdown"]["total"] for g in groups for i in g["items"]}

    filtered = scores(p2023)
    assert filtered == {title: scores(None)[title] for title in filtered}

    missing = str(uuid.uuid4())
    response = app_client.get("/api/library", params={"medium": "game", "period": missing})
    assert response.status_code == 404


def test_a_heart_counts_only_in_its_own_period_view(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    """ADR-0026: a ❤️ from 2025 shows and sorts in All periods and in 2025, not in 2026."""
    with sessions.begin() as db:
        seed_policies(db)
        y2025, y2026 = Period(name="2025"), Period(name="2026")
        db.add_all([y2025, y2026])
        db.flush()
        p2025, p2026 = str(y2025.id), str(y2026.id)
    replayed = add_game(app_client, "Replayed")
    better = add_game(app_client, "Better")
    first = replayed["sessions"][0]["id"]
    _play(app_client, first, p2025, "finished")
    replay = app_client.post(f"/api/entries/{replayed['id']}/sessions").json()["sessions"]
    [second] = [s for s in replay if s["id"] != first]
    _play(app_client, second["id"], p2026, "finished")
    app_client.patch(f"/api/sessions/{second['id']}", json={"quality": 2, "enjoyment": 2})
    app_client.patch(
        f"/api/sessions/{better['sessions'][0]['id']}",
        json={"status": "finished", "period_id": p2026, "quality": 5, "enjoyment": 5},
    ).raise_for_status()
    added = app_client.post(
        "/api/hall-of-fame/period-favourites", json={"session_id": first, "period_id": p2025}
    )
    assert added.status_code == 200, added.text

    def finished(period: str | None, **extra: str) -> list[tuple[str, bool]]:
        params = {"medium": "game", **extra} | ({} if period is None else {"period": period})
        groups = app_client.get("/api/library", params=params).json()["groups"]
        return [
            (i["title"], i["period_favourite"])
            for g in groups
            if g["key"] == "finished"
            for i in g["items"]
        ]

    assert finished(None) == [("Replayed", True), ("Better", False)]
    assert finished(p2025) == [("Replayed", True)]
    assert finished(p2026) == [("Better", False), ("Replayed", False)]

    policies = {p["name"]: p["id"] for p in app_client.get("/api/sort-policies").json()}
    spreadsheet = policies["Spreadsheet order"]

    def group_of(period: str | None) -> str:
        params = {"medium": "game", "policy": spreadsheet}
        params |= {} if period is None else {"period": period}
        groups = app_client.get("/api/library", params=params).json()["groups"]
        [key] = [g["key"] for g in groups for i in g["items"] if i["title"] == "Replayed"]
        return str(key)

    assert group_of(None) == "period_favourites"
    assert group_of(p2025) == "period_favourites"
    assert group_of(p2026) == "finished"


def test_a_period_row_shows_that_periods_session(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    """The owner's Lego Batman (stage 51, ADR-0027): Finished in Childhood, Dropped in 2026. A
    PERIOD view groups, rates and edits the row by that PERIOD's SESSION; All periods by the
    latest."""
    with sessions.begin() as db:
        childhood, y2026 = Period(name="Childhood"), Period(name="2026")
        db.add_all([childhood, y2026])
        db.flush()
        p_child, p2026 = str(childhood.id), str(y2026.id)
    game = add_game(app_client, "Lego Batman")
    first = game["sessions"][0]["id"]
    app_client.patch(
        f"/api/sessions/{first}",
        json={"status": "finished", "period_id": p_child, "quality": 4, "enjoyment": 5},
    ).raise_for_status()
    added = app_client.post(f"/api/entries/{game['id']}/sessions").json()["sessions"]
    [second] = [s for s in added if s["id"] != first]
    app_client.patch(
        f"/api/sessions/{second['id']}",
        json={"status": "dropped", "period_id": p2026, "quality": 2},
    ).raise_for_status()

    def row(period: str | None) -> tuple[str, dict[str, object]]:
        params = {"medium": "game"} | ({} if period is None else {"period": period})
        groups = app_client.get("/api/library", params=params).json()["groups"]
        [(key, item)] = [(g["key"], i) for g in groups for i in g["items"]]
        return key, item

    key, item = row(p_child)
    assert key == "finished"
    assert (item["status"], item["quality"], item["enjoyment"]) == ("finished", 4, 5)
    assert item["session_id"] == item["rated_session_id"] == first
    for period in (p2026, None):
        key, item = row(period)
        assert key == "dropped"
        assert (item["status"], item["quality"], item["enjoyment"]) == ("dropped", 2, None)
        assert item["session_id"] == item["rated_session_id"] == second["id"]


def test_a_row_with_no_rated_session_in_the_period_shows_no_ratings(
    app_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    """In one PERIOD, ratings from another PERIOD's SESSION don't show; a rating edit goes to
    the shown SESSION."""
    with sessions.begin() as db:
        y2025, y2026 = Period(name="2025"), Period(name="2026")
        db.add_all([y2025, y2026])
        db.flush()
        p2025, p2026 = str(y2025.id), str(y2026.id)
    game = add_game(app_client, "Replayed")
    first = game["sessions"][0]["id"]
    _play(app_client, first, p2025, "finished")
    added = app_client.post(f"/api/entries/{game['id']}/sessions").json()["sessions"]
    [second] = [s for s in added if s["id"] != first]
    app_client.patch(
        f"/api/sessions/{second['id']}",
        json={"status": "finished", "period_id": p2026, "quality": 3},
    ).raise_for_status()

    body = app_client.get("/api/library", params={"medium": "game", "period": p2025}).json()
    [item] = [i for g in body["groups"] for i in g["items"]]
    assert item["quality"] is None
    assert item["session_id"] == item["rated_session_id"] == first
