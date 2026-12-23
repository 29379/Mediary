"""WANT lines and the Wanted listing (stage 31): CRUD, uniqueness, the MEDIUM rule, filters,
sorts, the library and merge, and a fixed query count."""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session, sessionmaker

from mediary.library.enums import CopyFormat, Medium, PlatformKind
from mediary.library.models import Entry, EntrySession, Platform, WantLine, Work
from mediary.library.wanted import WantedSort, list_wanted


def add_platform(client: TestClient, name: str, **fields: Any) -> str:
    response = client.post("/api/platforms", json={"name": name, **fields})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def add_entry(client: TestClient, title: str, medium: str = "game", **fields: Any) -> str:
    body = {"medium": medium, "title": title, **fields}
    response = client.post("/api/entries", json=body)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def want(client: TestClient, entry_id: str, platform_id: str) -> Any:
    return client.post(f"/api/entries/{entry_id}/want-lines", json={"platform_id": platform_id})


def lines_of(entry: dict[str, Any]) -> list[tuple[str, str | None]]:
    return [(w["platform_name"], w["format"]) for w in entry["want_lines"]]


def test_two_want_lines_and_the_drm_free_filter(app_client: TestClient) -> None:
    """Acceptance 1: a PS5 line and a GOG line are two lines; DRM-free shows GOG. Each takes
    its PLATFORM's format (23/12/2026)."""
    ps5 = add_platform(app_client, "PS5", media=["game"], format="physical")
    gog = add_platform(app_client, "GOG", kind="store", media=["game"], drm_free=True)
    game = add_entry(app_client, "Elden Ring", priority=2)
    assert want(app_client, game, ps5).status_code == 201
    entry = want(app_client, game, gog).json()
    assert lines_of(entry) == [("GOG", "digital"), ("PS5", "physical")]
    assert [w["drm_free"] for w in entry["want_lines"]] == [True, False]

    every = app_client.get("/api/wanted").json()
    assert [(r["platform_name"], r["format"]) for r in every] == [
        ("GOG", "digital"),
        ("PS5", "physical"),
    ]
    drm_free = app_client.get("/api/wanted", params={"drm_free": True}).json()
    assert [(r["title"], r["platform_name"]) for r in drm_free] == [("Elden Ring", "GOG")]
    assert drm_free[0]["priority"] == 2
    assert drm_free[0]["cover"]["generated"] is True
    not_free = app_client.get("/api/wanted", params={"drm_free": False}).json()
    assert [r["platform_name"] for r in not_free] == ["PS5"]


def test_lines_are_unique_and_follow_the_medium(app_client: TestClient) -> None:
    pc = add_platform(app_client, "PC", media=["game"], format="physical")
    blu_ray = add_platform(app_client, "Blu-ray", kind="format", media=["film"], format="physical")
    either = add_platform(app_client, "Any platform", kind="any")
    game = add_entry(app_client, "Hades")
    film = add_entry(app_client, "Alien", medium="film")

    assert want(app_client, game, pc).status_code == 201
    assert want(app_client, game, pc).status_code == 409  # one line per PLATFORM
    both = want(app_client, game, either).json()  # "Either": any platform, no format
    assert lines_of(both) == [("Any platform", None), ("PC", "physical")]
    assert both["want_lines"][0]["platform_kind"] == "any"
    assert want(app_client, game, blu_ray).status_code == 422  # another MEDIUM
    assert lines_of(want(app_client, film, blu_ray).json()) == [("Blu-ray", "physical")]

    # A change that would duplicate a line is refused; a free one goes through.
    first = both["want_lines"][0]
    refused = app_client.patch(f"/api/want-lines/{first['id']}", json={"platform_id": pc})
    assert refused.status_code == 409
    other = add_platform(app_client, "Steam", kind="store", media=["game"])
    moved = app_client.patch(f"/api/want-lines/{first['id']}", json={"platform_id": other}).json()
    assert lines_of(moved) == [("PC", "physical"), ("Steam", "digital")]
    gone = app_client.delete(f"/api/want-lines/{first['id']}").json()
    assert lines_of(gone) == [("PC", "physical")]
    assert app_client.delete(f"/api/want-lines/{first['id']}").status_code == 404


def test_either_is_only_for_want_lines(app_client: TestClient) -> None:
    """ "Either" (kind any) is no COPY's or SESSION's PLATFORM, and can't be one that has
    them."""
    either = add_platform(app_client, "Any platform", kind="any")
    game = add_entry(app_client, "Hades")
    copy = app_client.post(f"/api/entries/{game}/copies", json={"platform_id": either})
    assert copy.status_code == 422
    entry = app_client.get(f"/api/entries/{game}").json()
    session = app_client.patch(
        f"/api/sessions/{entry['sessions'][0]['id']}", json={"platform_id": either}
    )
    assert session.status_code == 422


def test_filters_sorts_and_the_library(app_client: TestClient) -> None:
    steam = add_platform(app_client, "Steam", kind="store", media=["game"])
    ps5 = add_platform(app_client, "PS5", media=["game"], format="physical")
    dvd = add_platform(app_client, "DVD", kind="format", media=["film"], format="physical")
    either = add_platform(app_client, "Any platform", kind="any")
    a = add_entry(app_client, "Zelda", priority=1)
    b = add_entry(app_client, "Alan Wake 2")  # no PRIORITY: last by priority
    c = add_entry(app_client, "Celeste", priority=5)
    film = add_entry(app_client, "Alien", medium="film", priority=3)
    want(app_client, a, ps5)
    want(app_client, b, steam)
    want(app_client, c, either)
    want(app_client, film, dvd)

    def titles(**params: Any) -> list[str]:
        return [r["title"] for r in app_client.get("/api/wanted", params=params).json()]

    assert titles() == ["Zelda", "Alien", "Celeste", "Alan Wake 2"]
    assert titles(sort="title") == ["Alan Wake 2", "Alien", "Celeste", "Zelda"]
    assert titles(medium="game") == ["Zelda", "Celeste", "Alan Wake 2"]
    assert titles(platform_id=steam) == ["Alan Wake 2"]
    # "Either" matches both formats.
    assert titles(format="physical", sort="title") == ["Alien", "Celeste", "Zelda"]
    assert titles(format="digital", sort="title") == ["Alan Wake 2", "Celeste"]

    library = app_client.get("/api/library", params={"medium": "game"}).json()
    rows = {i["title"]: i for g in library["groups"] for i in g["items"]}
    assert rows["Zelda"]["want_lines"] == [{"platform": "PS5", "format": "physical"}]
    assert rows["Celeste"]["want_lines"] == [{"platform": "Any platform", "format": None}]


def test_deleting_an_entry_drops_its_lines_and_merge_moves_them(app_client: TestClient) -> None:
    steam = add_platform(app_client, "Steam", kind="store", media=["game"])
    ps5 = add_platform(app_client, "PS5", media=["game"], format="physical")
    kept = add_entry(app_client, "Hades")
    duplicate = add_entry(app_client, "Hades Duplicate Edition")
    want(app_client, kept, steam)
    want(app_client, duplicate, steam)  # the same line: not doubled
    want(app_client, duplicate, ps5)
    merged = app_client.post(
        f"/api/entries/{duplicate}/merge", json={"target_entry_id": kept}
    ).json()
    assert lines_of(merged["entry"]) == [("PS5", "physical"), ("Steam", "digital")]
    assert merged["moved"]["want lines"] == 1

    assert app_client.delete(f"/api/entries/{kept}").status_code == 204
    assert app_client.get("/api/wanted").json() == []
    assert app_client.delete(f"/api/platforms/{steam}").status_code == 204  # no longer in use


def _seed_wanted(db: Session, count: int, offset: int) -> None:
    store = db.query(Platform).filter_by(name="GOG").one_or_none()
    if store is None:
        store = Platform(name="GOG", media=["game"], kind=PlatformKind.STORE, drm_free=True)
        db.add(store)
    for number in range(offset, offset + count):
        work = Work(medium=Medium.GAME, original_title=f"Game {number}")
        entry = Entry(work=work, priority=number % 10 + 1)
        entry.sessions.append(EntrySession(sequence=1))
        entry.want_lines.append(WantLine(platform=store, format=CopyFormat.DIGITAL))
        db.add(entry)


def _count_queries(sessions: sessionmaker[Session]) -> int:
    engine = sessions.kw["bind"]
    statements: list[str] = []

    def record(*args: object) -> None:
        statements.append(str(args[2]))

    event.listen(engine, "before_cursor_execute", record)
    try:
        with sessions() as db:
            rows = list_wanted(db, drm_free=True, sort=WantedSort.TITLE)
            assert rows
    finally:
        event.remove(engine, "before_cursor_execute", record)
    return len(statements)


def test_wanted_query_count_does_not_grow(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as db:
        _seed_wanted(db, 2, 0)
    small = _count_queries(sessions)
    with sessions.begin() as db:
        _seed_wanted(db, 40, 100)
    assert _count_queries(sessions) == small
    assert small <= 4
