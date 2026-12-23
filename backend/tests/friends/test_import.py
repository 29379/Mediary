"""FRIENDS import (stage 41): idempotent upserts, TOMBSTONES, cover reuse, removal, hostile
files, format migration, and my own data left alone."""

import gzip
import json
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from mediary.covers.enums import CropMethod
from mediary.covers.models import Cover
from mediary.covers.storage import CoverStore
from mediary.db import create_db_engine, session_factory
from mediary.db.registry import load_metadata
from mediary.friends import service as friend_service
from mediary.friends.covers import remove_friend, reuse_local_covers
from mediary.friends.export import build_friends_file
from mediary.friends.format import FriendsFile
from mediary.friends.importer import import_friends_file
from mediary.friends.migrate import migrate
from mediary.friends.models import (
    Friend,
    FriendEntryRow,
    FriendHofRow,
    FriendSessionRow,
    FriendWorkRow,
)
from mediary.friends.reader import FriendsFileError, parse_friends_bytes
from mediary.library.enums import DatePrecision, Medium
from mediary.library.models import Entry, EntrySession, Work, WorkExternalId
from mediary.library.service import delete_entry
from tests.dashboards.library_seed import seed_library


@pytest.fixture
def other() -> Iterator[Session]:
    """The friend's own Mediary (a second install)."""
    engine = create_db_engine("sqlite:///:memory:")
    load_metadata().create_all(engine)
    with session_factory(engine)() as session:
        seed_library(session)
        for work in session.scalars(select(Work)):
            session.add(
                WorkExternalId(
                    work_id=work.id,
                    source="steam",
                    value=str(abs(hash(work.original_title)) % 10**6),
                )
            )
        session.flush()
        yield session
    engine.dispose()


def _gz(content: FriendsFile | dict[str, Any]) -> bytes:
    text = content.model_dump_json() if isinstance(content, FriendsFile) else json.dumps(content)
    return gzip.compress(text.encode("utf-8"))


def _counts(db: Session) -> dict[str, int]:
    return {
        model.__tablename__: db.scalar(select(func.count()).select_from(model)) or 0
        for model in (Friend, FriendWorkRow, FriendEntryRow, FriendSessionRow, FriendHofRow)
    }


def test_reimport_is_idempotent_and_older_rows_are_ignored(db: Session, other: Session) -> None:
    content = build_friends_file(other)
    first = import_friends_file(db, content, "Anna")
    assert first.created and first.added["entries"] == 7
    before = _counts(db)
    second = import_friends_file(db, content, None)
    assert not second.created and second.friend_id == first.friend_id
    assert _counts(db) == before
    assert second.skipped_older == sum(first.added.values())

    alpha = next(s for s in content.sessions if s.quality == 10)
    older = content.model_copy(
        update={
            "sessions": [
                s.model_copy(update={"quality": 1, "updated_at": s.updated_at - timedelta(days=1)})
                if s.id == alpha.id
                else s
                for s in content.sessions
            ]
        }
    )
    import_friends_file(db, older)
    row = db.scalar(select(FriendSessionRow).where(FriendSessionRow.remote_id == alpha.id))
    assert row is not None and row.quality == 10


def test_tombstone_removes_the_friends_row(db: Session, other: Session) -> None:
    import_friends_file(db, build_friends_file(other), "Anna")
    bravo = other.scalar(select(Entry).join(Work).where(Work.original_title == "Bravo"))
    assert bravo is not None
    bravo_id = bravo.id
    delete_entry(other, bravo)
    report = import_friends_file(db, build_friends_file(other))
    assert report.deleted >= 1
    assert db.scalar(select(FriendEntryRow).where(FriendEntryRow.remote_id == bravo_id)) is None
    titles = set(db.scalars(select(FriendWorkRow.original_title)))
    assert "Bravo" not in titles and "Alpha" in titles


def test_a_tombstone_never_touches_my_rows(db: Session, other: Session) -> None:
    mine = seed_library(db, suffix=" mine")
    content = build_friends_file(other)
    stones = [
        {"kind": "entry", "id": str(mine.entries["Alpha"]), "deleted_at": "2026-01-01T00:00:00"},
        {"kind": "session", "id": str(mine.sessions["Bravo"]), "deleted_at": "2026-01-01T00:00:00"},
    ]
    data = json.loads(content.model_dump_json())
    data["tombstones"] = stones
    import_friends_file(db, parse_friends_bytes(_gz(data)), "Anna")
    assert db.get(Entry, mine.entries["Alpha"]) is not None
    assert db.get(EntrySession, mine.sessions["Bravo"]) is not None


def _with(data: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return {**data, **changes}


def test_hostile_files_are_refused(other: Session) -> None:
    data = json.loads(build_friends_file(other).model_dump_json())
    bomb = gzip.compress(b"[" + b" " * 200_000_000 + b"]")
    with pytest.raises(FriendsFileError, match="unpacks to more than"):
        parse_friends_bytes(bomb)
    with pytest.raises(FriendsFileError, match="doesn't match"):
        parse_friends_bytes(_gz(_with(data, notes=["x"])))
    work = {**data["works"][0], "cover_url": "https://evil.example/x.jpg"}
    with pytest.raises(FriendsFileError, match="doesn't match"):
        parse_friends_bytes(_gz(_with(data, works=[work, *data["works"][1:]])))
    future = (datetime.now() + timedelta(days=3)).isoformat()
    entry = {**data["entries"][0], "updated_at": future}
    with pytest.raises(FriendsFileError, match="future"):
        parse_friends_bytes(_gz(_with(data, entries=[entry, *data["entries"][1:]])))
    with pytest.raises(FriendsFileError, match="nested too deeply"):
        parse_friends_bytes(_gz(_with(data, periods=[[[[[[[[[[[[[[1]]]]]]]]]]]]]])))
    with pytest.raises(FriendsFileError, match="not a Mediary"):
        parse_friends_bytes(b"not gzip at all")
    with pytest.raises(FriendsFileError, match="format version 9"):
        parse_friends_bytes(_gz(_with(data, format_version=9)))
    bad_id = {**data["entries"][0], "id": "not-a-uuid"}
    with pytest.raises(FriendsFileError):
        parse_friends_bytes(_gz(_with(data, entries=[bad_id, *data["entries"][1:]])))


def test_a_bad_external_id_is_dropped(db: Session, other: Session) -> None:
    data = json.loads(build_friends_file(other).model_dump_json())
    data["works"][0]["external_ids"] = {"steam": "../../etc/passwd", "wikidata": "Q42"}
    report = import_friends_file(db, parse_friends_bytes(_gz(data)), "Anna")
    row = db.scalar(
        select(FriendWorkRow).where(FriendWorkRow.remote_id == uuid.UUID(data["works"][0]["id"]))
    )
    assert row is not None and row.external_ids == {"wikidata": "Q42"}
    assert any("malformed steam" in w for w in report.warnings)


def test_format_v0_migrates_to_v1(other: Session) -> None:
    v1 = json.loads(build_friends_file(other).model_dump_json())
    v0 = {
        k: v
        for k, v in v1.items()
        if k not in ("format", "format_version", "install_id", "periods")
    }
    v0 |= {"version": 0, "install": v1["install_id"]}
    migrated = migrate(v0)
    assert migrated["format_version"] == 1 and migrated["install_id"] == v1["install_id"]
    content = parse_friends_bytes(_gz(v0))
    assert str(content.install_id) == v1["install_id"] and content.periods == []


def _my_cover(db: Session, store: CoverStore, title: str, steam: str) -> str:
    work = Work(medium=Medium.GAME, original_title=title, release_precision=DatePrecision.UNKNOWN)
    work.external_ids = [WorkExternalId(source="steam", value=steam)]
    entry = Entry(work=work, sessions=[EntrySession(sequence=1)])
    db.add(entry)
    db.flush()
    key = "a" * 64
    for kind in ("full", "tile", "thumb"):
        path = store.derivative_path(kind, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"webp")
    db.add(
        Cover(
            entry_id=entry.id,
            source="steam",
            url=None,
            original_hash="h",
            original_file="o.jpg",
            width=1,
            height=1,
            method=CropMethod.NONE,
            derivative_key=key,
            current=True,
        )
    )
    db.flush()
    return key


def test_cover_reuse_needs_no_request_and_removal_keeps_shared_files(
    db: Session, other: Session, tmp_path: Path
) -> None:
    store = CoverStore(tmp_path / "covers")
    alpha = other.scalar(select(Work).where(Work.original_title == "Alpha"))
    assert alpha is not None
    steam = next(i.value for i in alpha.external_ids if i.source == "steam")
    mine = _my_cover(db, store, "Alpha", steam)
    report = import_friends_file(
        db, build_friends_file(other), "Anna", reuse_covers=reuse_local_covers
    )
    row = db.scalar(select(FriendWorkRow).where(FriendWorkRow.original_title == "Alpha"))
    assert row is not None and row.cover_key == mine and row.local_work_id is not None
    assert report.covers_reused == 1
    assert row.id not in report.covers_to_fetch

    # Another friend's own fetched cover, used only by them.
    friend_b = import_friends_file(
        db, build_friends_file(other).model_copy(update={"install_id": uuid.uuid4()}), "Ben"
    )
    b_row = db.scalar(
        select(FriendWorkRow).where(
            FriendWorkRow.friend_id == friend_b.friend_id, FriendWorkRow.original_title == "Bravo"
        )
    )
    assert b_row is not None
    only_b = "b" * 64
    for kind in ("full", "tile", "thumb"):
        store.derivative_path(kind, only_b).write_bytes(b"webp")
    b_row.cover_original, b_row.cover_key = None, only_b
    db.flush()

    ben = db.get(Friend, friend_b.friend_id)
    assert ben is not None
    deleted = remove_friend(db, store, ben)
    assert deleted == 3 and not store.derivative_path("thumb", only_b).exists()
    assert store.derivative_path("thumb", mine).exists()  # mine and Anna's stay
    assert (
        db.scalar(
            select(func.count())
            .select_from(FriendWorkRow)
            .where(FriendWorkRow.friend_id == friend_b.friend_id)
        )
        == 0
    )
    anna = db.get(Friend, report.friend_id)
    assert anna is not None
    remove_friend(db, store, anna)
    assert store.derivative_path("thumb", mine).exists()  # my COVER still uses it


def test_import_api_leaves_my_data_alone_and_fetches_nothing_when_reused(
    app_client: TestClient,
    sessions: sessionmaker[Session],
    other: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with sessions.begin() as db:
        seed_library(db, suffix=" mine")

    def snapshot() -> list[Any]:
        library = app_client.get("/api/library", params={"medium": "game"}).json()
        widgets = [
            app_client.get(f"/api/dashboards/widgets/{kind}").json()
            for kind in ("counts", "distributions", "scatter", "hall-of-fame", "top-by-year")
        ]
        with sessions.begin() as db:  # keeps the install UUID
            mine = json.loads(build_friends_file(db).model_dump_json())
        mine.pop("exported_at")
        return [library, widgets, mine]

    before = snapshot()
    data = json.loads(build_friends_file(other).model_dump_json())
    for work in data["works"]:
        work["external_ids"] = {}  # nothing to fetch a cover with
    path = tmp_path / "anna.mediary.json.gz"
    path.write_bytes(_gz(data))

    def no_pipeline(*_: object, **__: object) -> None:
        raise AssertionError("no cover request expected")

    monkeypatch.setattr(friend_service, "open_pipeline", no_pipeline)
    started = app_client.post("/api/friends/import", json={"path": str(path)})
    assert started.status_code == 202, started.text
    job = _wait(app_client, started.json()["job_id"])
    assert job["status"] == "succeeded", job
    assert job["result"]["friend_name"] == "anna"
    friends = app_client.get("/api/friends").json()
    assert [(f["name"], f["entries"]) for f in friends] == [("anna", {"game": 7})]
    assert snapshot() == before

    bad = tmp_path / "bad.mediary.json.gz"
    bad.write_bytes(_gz({**data, "pins": [1]}))
    failed = _wait(
        app_client, app_client.post("/api/friends/import", json={"path": str(bad)}).json()["job_id"]
    )
    assert failed["status"] == "failed" and "doesn't match" in (failed["message"] or "")

    assert app_client.delete(f"/api/friends/{friends[0]['id']}").status_code == 204
    assert app_client.get("/api/friends").json() == []
    assert (
        app_client.post("/api/friends/import", json={"path": "C:/Windows/win.ini"}).status_code
        == 422
    )


def _wait(client: TestClient, job_id: str) -> dict[str, Any]:
    import time

    for _ in range(200):
        job: dict[str, Any] = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("succeeded", "failed"):
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish")
