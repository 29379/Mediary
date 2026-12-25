"""Cover operations on one entry: add, re-crop, reject, accept, to-check."""

import io
import uuid
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy.orm import Session, sessionmaker

from mediary.covers import service
from mediary.covers.enums import CropMethod
from mediary.covers.storage import CoverStore, CoverStoreError
from mediary.library.enums import Medium
from mediary.library.models import Work
from mediary.library.rules import new_entry


def png(colour: str, size: tuple[int, int]) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture
def store(tmp_path: Path) -> CoverStore:
    return CoverStore.for_data_dir(tmp_path / "data")


@pytest.fixture
def entry_id(sessions: sessionmaker[Session]) -> uuid.UUID:
    with sessions.begin() as db:
        entry = new_entry(Work(medium=Medium.GAME, original_title="Celeste"))
        db.add(entry)
        db.flush()
        return entry.id


def test_upload_autocrops_and_same_bytes_reuse_the_cover(
    sessions: sessionmaker[Session], store: CoverStore, entry_id: uuid.UUID
) -> None:
    wide = png("red", (1600, 600))
    first = service.upload(sessions, store, entry_id, wide)
    service.upload(sessions, store, entry_id, png("blue", (800, 600)))
    again = service.upload(sessions, store, entry_id, wide)

    assert again == first
    with sessions() as db:
        covers = service.entry_covers(db, entry_id)
        assert [(c.source, c.current) for c in covers] == [("upload", True), ("upload", False)]
        # 1600x600 → 4:3 keeps 800x600 and drops half: flagged for checking.
        assert covers[0].crop_box is not None
        assert covers[0].crop_box[2] - covers[0].crop_box[0] == 800
        assert covers[0].to_check
        # 800x600 is already 4:3: resized only.
        assert covers[1].method is CropMethod.NONE and covers[1].crop_box is None
        assert [c.id for c in service.covers_to_check(db)] == [first]


def test_unreadable_or_empty_uploads_are_refused(
    sessions: sessionmaker[Session], store: CoverStore, entry_id: uuid.UUID
) -> None:
    for data in (b"", b"not an image"):
        with pytest.raises(CoverStoreError):
            service.upload(sessions, store, entry_id, data)
    with sessions() as db:
        assert service.entry_covers(db, entry_id) == []


def test_manual_recrop_then_auto_recrop(
    sessions: sessionmaker[Session], store: CoverStore, entry_id: uuid.UUID
) -> None:
    cover_id = service.upload(sessions, store, entry_id, png("red", (1600, 600)))
    with sessions() as db:
        auto_key = service.find_cover(service.entry_covers(db, entry_id), None).derivative_key

    service.recrop_cover(sessions, store, entry_id, None, (0, 0, 800, 600))
    with sessions() as db:
        cover = service.find_cover(service.entry_covers(db, entry_id), cover_id)
        assert (cover.crop_box, cover.method, cover.score, cover.to_check) == (
            [0, 0, 800, 600],
            CropMethod.MANUAL,
            None,
            False,
        )
        assert cover.derivative_key is not None
        assert store.derivative_path("full", cover.derivative_key).is_file()

    service.recrop_cover(sessions, store, entry_id, cover_id, None)
    with sessions() as db:
        cover = service.find_cover(service.entry_covers(db, entry_id), cover_id)
        assert cover.method is not CropMethod.MANUAL
        assert cover.derivative_key == auto_key


@pytest.mark.parametrize(
    ("box", "message"),
    [
        # Round 4 (K.3): a box may reach past the image (padding), but must overlap it and
        # stay within 3x its width and height.
        ((1600, 0, 2400, 600), "overlap"),
        ((0, -2000, 3200, 400), "at most 3 times"),
        ((0, 0, 600, 600), "4:3"),
        ((10, 10, 10, 10), "overlap"),
    ],
)
def test_invalid_manual_boxes(
    sessions: sessionmaker[Session],
    store: CoverStore,
    entry_id: uuid.UUID,
    box: tuple[int, int, int, int],
    message: str,
) -> None:
    service.upload(sessions, store, entry_id, png("red", (1600, 600)))
    with pytest.raises(service.InvalidCropError, match=message):
        service.recrop_cover(sessions, store, entry_id, None, box)


def test_reject_falls_back_to_the_newest_kept_cover_and_accept_clears_the_flag(
    sessions: sessionmaker[Session], store: CoverStore, entry_id: uuid.UUID
) -> None:
    first = service.upload(sessions, store, entry_id, png("red", (800, 600)))
    second = service.upload(sessions, store, entry_id, png("blue", (1600, 600)))

    with sessions.begin() as db:
        covers = service.entry_covers(db, entry_id)
        service.accept(service.find_cover(covers, second))
        db.flush()
        assert service.covers_to_check(db) == []
        current = service.reject(covers, service.find_cover(covers, second))
        assert current is not None and current.id == first

    with sessions.begin() as db:
        assert service.covers_to_check(db) == []
        assert service.choose(db, entry_id, second).rejected is False

    with sessions() as db, pytest.raises(service.NotFoundError):
        service.find_cover(service.entry_covers(db, entry_id), uuid.uuid4())


def test_prune_deletes_only_files_no_cover_uses(
    sessions: sessionmaker[Session], store: CoverStore, entry_id: uuid.UUID
) -> None:
    """K.4: an old crop's derivatives go; the current crop and every original stay."""
    halves = Image.new("RGB", (1600, 600), "red")
    halves.paste("blue", (800, 0, 1600, 600))
    buffer = io.BytesIO()
    halves.save(buffer, format="PNG")
    cover_id = service.upload(sessions, store, entry_id, buffer.getvalue())
    service.recrop_cover(sessions, store, entry_id, None, (0, 0, 800, 600))
    with sessions() as db:
        old_key = service.find_cover(service.entry_covers(db, entry_id), cover_id).derivative_key
    assert old_key is not None
    service.recrop_cover(sessions, store, entry_id, None, (800, 0, 1600, 600))
    with sessions() as db:
        cover = service.find_cover(service.entry_covers(db, entry_id), cover_id)
        new_key, original = cover.derivative_key, cover.original_file
    assert new_key is not None

    with sessions() as db:
        counted = service.prune_cover_files(db, store, dry_run=True)
    old_files = {store.derivative_path(kind, old_key) for kind in ("full", "tile", "thumb")}
    assert set(counted) == old_files
    assert all(path.is_file() for path in old_files)  # a dry run deletes nothing

    with sessions() as db:
        service.prune_cover_files(db, store, dry_run=False)
    assert not any(path.exists() for path in old_files)
    assert store.derivative_path("thumb", new_key).is_file()
    assert store.original_path(original).is_file()


def test_entries_with_current_source_skip_hand_crops_and_other_sources(
    sessions: sessionmaker[Session], store: CoverStore
) -> None:
    def game(title: str, source: str, *, manual: bool = False) -> uuid.UUID:
        with sessions.begin() as db:
            entry = new_entry(Work(medium=Medium.GAME, original_title=title))
            db.add(entry)
            db.flush()
            cover = service.add_image(
                db,
                store,
                entry,
                [],
                png(title.lower(), (800, 600)),
                source=source,
                url=f"https://x.test/{title}",
            )
            if manual:
                cover.method = CropMethod.MANUAL
            return entry.id

    rawg = game("Red", "rawg")
    game("Blue", "rawg", manual=True)
    game("Tan", "steam")

    with sessions() as db:
        assert service.entries_with_current_source(db, "rawg") == [(rawg, "Red")]
        assert service.entries_with_current_source(db, "rawg", Medium.FILM) == []
