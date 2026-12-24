"""One friend vs me (stage 42): Pearson, disagreements, overlap, picks, the friend pages and
"add to my backlog"."""

import math
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from mediary.friends.compare import FriendWorkView, Ratings, Side, compare, pearson
from mediary.friends.export import build_friends_file
from mediary.friends.importer import import_friends_file
from mediary.library.enums import Medium
from tests.dashboards.library_seed import seed_library


def _view(
    title: str,
    theirs: tuple[int | None, int | None],
    mine: tuple[int | None, int | None] | None,
    *,
    played: bool = True,
    fav: bool = False,
) -> FriendWorkView:
    return FriendWorkView(
        friend_work_id=uuid.uuid4(),
        title=title,
        release_year=None,
        thumb="",
        generated=True,
        my_entry_id=uuid.uuid4() if mine is not None else None,
        theirs=Side(uuid.uuid4(), Ratings(*theirs), played, fav),
        mine=Side(uuid.uuid4(), Ratings(*mine), True, fav) if mine is not None else None,
    )


def test_pearson_matches_a_hand_computed_value() -> None:
    # x = 2, 4, 6, 8, 10; y = 4, 4, 8, 6, 10: r = 28 / sqrt(40 * 27.2) = 0.8489
    pairs = [(2.0, 4.0), (4.0, 4.0), (6.0, 8.0), (8.0, 6.0), (10.0, 10.0)]
    r = pearson(pairs)
    assert r is not None and math.isclose(r, 28 / math.sqrt(40 * 27.2))
    assert pearson([(1.0, 2.0)]) is None
    assert pearson([(1.0, 2.0), (1.0, 3.0)]) is None


def test_comparison_of_a_synthetic_friend() -> None:
    views = [
        _view("A", (2, 2), (4, 4)),
        _view("B", (4, 4), (4, 9)),
        _view("C", (6, 6), (8, 8), fav=True),
        _view("D", (8, 8), (6, 6)),
        _view("E", (10, 10), (10, 10)),
        _view("Pick 1", (9, 7), None),
        _view("Pick 2", (5, 10), None, fav=True),
        _view("Backlog only", (None, None), None, played=False),
    ]
    result = compare(views, Medium.GAME, min_shared=5, top=3, max_picks=10)
    assert result.shared == 5 and result.shared_rated == {"quality": 5, "enjoyment": 5}
    q = result.similarity["quality"]
    assert q is not None and math.isclose(q, round(28 / math.sqrt(40 * 27.2), 3))
    assert [(d.view.title, d.difference) for d in result.disagreements["enjoyment"]] == [
        ("B", -5),
        ("A", -2),
        ("C", -2),
    ]
    assert [v.title for v in result.shared_favourites] == ["C"]
    assert [v.title for v in result.picks] == ["Pick 2", "Pick 1"]
    few = compare(views, Medium.GAME, min_shared=6, top=3, max_picks=10)
    assert few.similarity == {"quality": None, "enjoyment": None}


@pytest.fixture
def anna(app_client: TestClient, sessions: sessionmaker[Session], tmp_path: Path) -> str:
    """Me: the seed library with ' mine' period names; Anna: the same games + an extra."""
    from mediary.db import create_db_engine, session_factory
    from mediary.db.registry import load_metadata
    from mediary.library.enums import DatePrecision, Status
    from mediary.library.models import Entry, EntrySession, Work

    with sessions.begin() as db:
        seed_library(db, suffix=" mine")
    engine = create_db_engine("sqlite:///:memory:")
    load_metadata().create_all(engine)
    with session_factory(engine)() as other:
        seed_library(other)
        other.add(
            Entry(
                work=Work(
                    medium=Medium.GAME,
                    original_title="Hotel",
                    release_precision=DatePrecision.UNKNOWN,
                ),
                sessions=[EntrySession(sequence=1, status=Status.FINISHED, quality=9, enjoyment=9)],
            )
        )
        other.flush()
        content = build_friends_file(other)
    engine.dispose()
    with sessions.begin() as db:
        report = import_friends_file(db, content, "Anna")
    return str(report.friend_id)


def test_friend_pages_are_read_only_views_of_their_data(app_client: TestClient, anna: str) -> None:
    library = app_client.get(f"/api/friends/{anna}/library", params={"medium": "game"}).json()
    titles = [i["title"] for i in library["items"]]
    assert set(titles) == {"Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf", "Hotel"}
    alpha = next(i for i in library["items"] if i["title"] == "Alpha")
    assert alpha["all_time"] and alpha["my_entry_id"] is not None
    hotel = next(i for i in library["items"] if i["title"] == "Hotel")
    assert hotel["my_entry_id"] is None
    counts = app_client.get(f"/api/friends/{anna}/widgets/counts").json()
    assert [(r["label"], r["total"]) for r in counts["rows"]] == [
        ("Childhood", 1),
        ("2025", 4),
        ("2026", 2),
        ("No period", 1),  # Hotel: finished, undated
    ]
    hof = app_client.get(f"/api/friends/{anna}/widgets/hall-of-fame").json()
    assert [i["title"] for i in hof["all_time"]] == ["Alpha"]
    periods = app_client.get(f"/api/friends/{anna}/periods").json()
    assert {p["name"] for p in periods} == {"Childhood", "2025", "2026"}

    result = app_client.get(f"/api/friends/{anna}/compare", params={"medium": "game"}).json()
    assert result["shared"] == 7
    assert result["similarity"]["quality"] == 1.0  # the same ratings
    assert [p["title"] for p in result["picks"]] == ["Hotel"]


def test_a_friends_library_is_ordered_by_my_sort_policy(app_client: TestClient, anna: str) -> None:
    # K.33 (beta round): Anna has my games with the same data, so her rows come in my order.
    mine = app_client.get("/api/library", params={"medium": "game"}).json()
    my_order = [i["title"] for group in mine["groups"] for i in group["items"]]
    library = app_client.get(f"/api/friends/{anna}/library", params={"medium": "game"}).json()
    hers = [i["title"] for i in library["items"]]

    assert [title for title in hers if title != "Hotel"] == my_order
    assert hers != sorted(hers)  # not by title


def test_add_to_my_backlog_then_409(
    app_client: TestClient, anna: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from mediary.library import quick_add as logic

    monkeypatch.setattr(logic, "run_complete_entry", lambda *a, **k: {})
    picks = app_client.get(f"/api/friends/{anna}/compare").json()["picks"]
    hotel = picks[0]["friend_work_id"]
    made = app_client.post(
        f"/api/friends/{anna}/works/{hotel}/add-to-backlog", json={"priority": 3}
    )
    assert made.status_code == 201, made.text
    entry = app_client.get(f"/api/entries/{made.json()['entry_id']}").json()
    assert entry["status"] == "backlog" and entry["priority"] == 3
    again = app_client.post(f"/api/friends/{anna}/works/{hotel}/add-to-backlog", json={})
    assert again.status_code == 409
    assert again.json()["detail"]["entry_id"] == made.json()["entry_id"]
    after = app_client.get(f"/api/friends/{anna}/compare").json()
    assert after["picks"] == []  # now mine
    assert (
        app_client.post(
            f"/api/friends/{uuid.uuid4()}/works/{hotel}/add-to-backlog", json={}
        ).status_code
        == 404
    )
