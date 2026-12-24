"""The FRIENDS FILE export (stage 40): the privacy scan, TOMBSTONES, the schema snapshot."""

import gzip
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mediary.friends.export import build_friends_file, write_friends_file
from mediary.friends.format import SCHEMA_PATH, FriendsFile, schema_text
from mediary.friends.models import Tombstone
from mediary.library.enums import CopyFormat, Medium
from mediary.library.models import Copy, Entry, EntrySession, Platform, Tag, WantLine
from mediary.library.service import delete_entry
from mediary.shopping.models import PriceOffer, Shop, ShoppingItem
from mediary.side_datasets.models import SideDataset, SideItem, SideSubject
from mediary.tierlists.models import Placement, Tier, TierList
from tests.dashboards.library_seed import Seeded, seed_library

SECRETS = {
    "note": "SECRET-NOTE-of-alpha",
    "replay note": "SECRET-NOTE-bravo-replay",
    "tag": "SECRET-TAG",
    "custom field": "SECRET-CUSTOM-VALUE",
    "side dataset": "SECRET-DATASET",
    "side subject": "SECRET-SUBJECT",
    "side item": "SECRET-BOSS",
    "tier list": "SECRET-TIERLIST",
    "tier": "SECRET-TIER-LABEL",
    "shop": "SECRET-SHOP",
    "shopping item": "SECRET-SHOPPING-ITEM",
    "api key": "SECRETKEY0123456789ABCDEF",
    "steam id": "76561197960287930",
}


def _private_library(db: Session) -> Seeded:
    seeded = seed_library(db)
    alpha = db.get(Entry, seeded.entries["Alpha"])
    assert alpha is not None
    alpha.pin_position = 4242
    alpha.custom_fields = {"mood": SECRETS["custom field"]}
    alpha.tags = [Tag(name=SECRETS["tag"])]
    alpha.work.details = {"steam_key": SECRETS["api key"], "steamid": SECRETS["steam id"]}
    first = db.get(EntrySession, seeded.sessions["Alpha"])
    replay = db.get(EntrySession, seeded.sessions["Bravo 2"])
    assert first is not None and replay is not None
    first.note = SECRETS["note"]
    replay.note = SECRETS["replay note"]
    switch = Platform(name="Switch", media=["game"], format=CopyFormat.PHYSICAL)
    db.add(switch)
    db.flush()
    db.add(Copy(entry_id=alpha.id, platform_id=switch.id, format=CopyFormat.PHYSICAL))
    want = WantLine(entry_id=seeded.entries["Echo"], platform_id=switch.id, format=None)
    db.add(want)
    dataset = SideDataset(name=SECRETS["side dataset"], rating_min=1, rating_max=6, parameters={})
    db.add(dataset)
    db.flush()
    subject = SideSubject(
        dataset_id=dataset.id, label=SECRETS["side subject"], short_label="S", position=0
    )
    db.add(subject)
    db.flush()
    db.add(
        SideItem(
            subject_id=subject.id, name=SECRETS["side item"], category="x", rating=5, play_order=0
        )
    )
    tier_list = TierList(name=SECRETS["tier list"], medium=Medium.GAME)
    db.add(tier_list)
    db.flush()
    tier = Tier(tier_list_id=tier_list.id, label=SECRETS["tier"], colour="#ff0000", position=0)
    db.add(tier)
    db.flush()
    db.add(Placement(tier_list_id=tier_list.id, entry_id=alpha.id, tier_id=tier.id, position=0))
    shop = Shop(name=SECRETS["shop"])
    db.add(shop)
    db.flush()
    item = ShoppingItem(name=SECRETS["shopping item"], want_line_id=want.id)
    db.add(item)
    db.flush()
    db.add(PriceOffer(item_id=item.id, shop_id=shop.id, price=987654))
    db.flush()
    return seeded


def _file_text(path: Path) -> str:
    with gzip.open(path, "rb") as handle:
        return handle.read().decode("utf-8")


def test_privacy_scan(db: Session, tmp_path: Path) -> None:
    seeded = _private_library(db)
    made = write_friends_file(db, tmp_path, keep=5)
    text = _file_text(made.path)
    for what, secret in SECRETS.items():
        assert secret not in text, what
    assert "4242" not in text  # the PIN
    assert "987654" not in text  # the price offer
    content = json.loads(text)
    assert set(content) == set(FriendsFile.model_fields)
    assert len(content["entries"]) == len(seeded.entries)
    assert made.counts["sessions"] == 8
    assert content["copies"][0]["platform"] == "Switch"
    assert {w["entry_id"] for w in content["want_lines"]} == {str(seeded.entries["Echo"])}
    assert not any("url" in key or "cover" in key for key in json.dumps(content).split('"'))
    FriendsFile.model_validate(content)  # the file validates against the strict model


def test_schema_snapshot_is_current() -> None:
    assert SCHEMA_PATH.read_text(encoding="utf-8") == schema_text(), (
        "run: uv run python -m mediary.friends.format"
    )


def test_deleted_entry_leaves_tombstones_for_it_and_its_rows(db: Session) -> None:
    seeded = seed_library(db)
    bravo = db.get(Entry, seeded.entries["Bravo"])
    assert bravo is not None
    delete_entry(db, bravo)
    kinds = {(t.kind, t.entity_id) for t in db.scalars(select(Tombstone))}
    assert ("entry", seeded.entries["Bravo"]) in kinds
    assert ("session", seeded.sessions["Bravo"]) in kinds
    assert ("session", seeded.sessions["Bravo 2"]) in kinds
    assert any(kind == "period_favourite" for kind, _ in kinds)  # ❤️ went by cascade
    content = build_friends_file(db)
    assert seeded.entries["Bravo"] not in {e.id for e in content.entries}
    assert ("entry", seeded.entries["Bravo"]) in {(t.kind, t.id) for t in content.tombstones}


def test_an_export_prunes_tombstones_older_than_30_days(db: Session, tmp_path: Path) -> None:
    # K.32 (beta round): the table was never pruned and every row went into every file.
    now = datetime.now(UTC).replace(tzinfo=None)
    old, recent = uuid.uuid4(), uuid.uuid4()
    db.add_all(
        [
            Tombstone(kind="entry", entity_id=old, deleted_at=now - timedelta(days=31)),
            Tombstone(kind="entry", entity_id=recent, deleted_at=now - timedelta(days=29)),
        ]
    )
    db.flush()

    write_friends_file(db, tmp_path, keep=5)

    assert {t.entity_id for t in db.scalars(select(Tombstone))} == {recent}
    content = build_friends_file(db)
    assert {t.id for t in content.tombstones} == {recent}


def test_hidden_entry_is_a_tombstone_and_unhiding_sends_it_again(db: Session) -> None:
    seeded = seed_library(db)
    alpha_id = seeded.entries["Alpha"]
    alpha = db.get(Entry, alpha_id)
    assert alpha is not None
    alpha.hidden_from_friends = True
    db.flush()
    hidden = build_friends_file(db)
    assert alpha_id not in {e.id for e in hidden.entries}
    assert seeded.sessions["Alpha"] not in {s.id for s in hidden.sessions}
    assert not hidden.all_time  # Alpha was the only 🏆
    assert ("entry", alpha_id) in {(t.kind, t.id) for t in hidden.tombstones}
    alpha.hidden_from_friends = False
    db.flush()
    shown = build_friends_file(db)
    assert alpha_id in {e.id for e in shown.entries}
    assert ("entry", alpha_id) not in {(t.kind, t.id) for t in shown.tombstones}


def test_install_id_is_stable(db: Session) -> None:
    first = build_friends_file(db).install_id
    assert build_friends_file(db).install_id == first
    assert isinstance(first, uuid.UUID)


def test_export_api_and_hide_flag(app_client: TestClient, sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as db:
        seeded = seed_library(db)
    alpha = str(seeded.entries["Alpha"])
    patched = app_client.patch(f"/api/entries/{alpha}", json={"hidden_from_friends": True})
    assert patched.status_code == 200, patched.text
    assert patched.json()["hidden_from_friends"] is True
    library = app_client.get("/api/library", params={"medium": "game"}).json()
    flags = {i["entry_id"]: i["hidden_from_friends"] for g in library["groups"] for i in g["items"]}
    assert flags[alpha] is True
    made = app_client.post("/api/friends/export")
    assert made.status_code == 200, made.text
    body = made.json()
    assert body["file"]["name"].endswith(".mediary.json.gz")
    assert body["counts"]["entries"] == len(seeded.entries) - 1
    assert body["counts"]["tombstones"] == 1
    listed = app_client.get("/api/friends/exports").json()
    assert [f["name"] for f in listed] == [body["file"]["name"]]
    download = app_client.get(f"/api/friends/exports/{body['file']['name']}")
    assert download.status_code == 200
    assert app_client.get("/api/friends/exports/..%2Fmediary.db").status_code == 404
