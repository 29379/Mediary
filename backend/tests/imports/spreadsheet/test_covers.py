"""Spreadsheet covers: drawing anchors → rows → ENTRIES (synthetic workbooks)."""

import io
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from mediary.covers.enums import CropMethod
from mediary.covers.models import Cover, set_current
from mediary.covers.storage import CoverStore, content_hash
from mediary.imports.spreadsheet import import_spreadsheet, run_import
from mediary.imports.spreadsheet.reader import AnchoredImage, open_workbook
from mediary.library.models import Work


def png(colour: str, size: tuple[int, int] = (960, 720)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="PNG")
    return buffer.getvalue()


RED, BLUE, GREEN, GREY = png("red"), png("blue"), png("green"), png("grey")


@pytest.fixture
def store(tmp_path: Path) -> CoverStore:
    return CoverStore.for_data_dir(tmp_path / "data")


@pytest.fixture
def book(make_xlsx: Any, row: Any) -> Path:
    return make_xlsx(
        {
            "Ancient_history": [row("Skyrim", finished=True), row("Toy Story 2")],
            "2026": [row("Celeste"), row("Skyrim", started=True), row("Tunic")],
        },
        images={
            "Ancient_history": [(2, RED), (3, BLUE)],
            # Tunic (row 4) has no picture; row 9 has no imported row.
            "2026": [(2, GREEN), (3, GREY), (9, RED)],
        },
    )


def _covers(db: Session, title: str) -> list[Cover]:
    work = db.scalars(select(Work).where(Work.original_title == title)).one()
    assert work.entry is not None
    return list(db.scalars(select(Cover).where(Cover.entry_id == work.entry.id)))


def test_reader_maps_drawing_anchors_to_sheet_rows(book: Path) -> None:
    with open_workbook(book) as workbook:
        anchored = workbook.images("2026")
        assert [image.row for image in anchored] == [2, 3, 9]
        assert workbook.read_part(anchored[0].part) == GREEN
        # The workbook's own xl/media/image1.png is anchored nowhere.
        assert workbook.images("Ancient_history")[1] == AnchoredImage(3, "xl/media/image3.png")


def test_a_sheet_without_drawings_has_no_images(make_xlsx: Any, row: Any) -> None:
    with open_workbook(make_xlsx({"2026": [row("Celeste")]})) as workbook:
        assert workbook.images("2026") == []


def test_covers_are_linked_to_their_rows_entries(
    sessions: sessionmaker[Session], book: Path, store: CoverStore
) -> None:
    with sessions.begin() as db:
        report = import_spreadsheet(db, book, covers=store)

    assert report.counts["covers Ancient_history"] == 2
    assert report.counts["covers 2026"] == 2
    assert report.counts["covers added"] == 4
    assert report.counts["covers unmapped"] == 1
    assert [w for w in report.warnings if w.startswith("cover")] == [
        "cover in '2026' row 9 has no imported row"
    ]
    with sessions() as db:
        (celeste,) = _covers(db, "Celeste")
        assert celeste.source == "spreadsheet"
        assert celeste.method is CropMethod.MANUAL
        assert celeste.crop_box is None and celeste.score is None
        assert celeste.current and not celeste.to_check
        assert store.original_path(celeste.original_file).read_bytes() == GREEN
        assert celeste.derivative_key is not None
        assert store.derivative_path("thumb", celeste.derivative_key).is_file()
        # Merged entry: both pictures kept, the newest sheet's one is current.
        skyrim = _covers(db, "Skyrim")
        assert sorted(c.original_hash for c in skyrim) == sorted(map(content_hash, [RED, GREY]))
        assert [c.original_hash for c in skyrim if c.current] == [content_hash(GREY)]
        assert _covers(db, "Tunic") == []


def test_dry_run_counts_without_writing(
    sessions: sessionmaker[Session], book: Path, store: CoverStore
) -> None:
    report = run_import(sessions, book, dry_run=True, covers=store)

    assert report.counts["covers 2026"] == 2
    assert "covers added" not in report.counts
    assert not store.root.exists()
    with sessions() as db:
        assert db.scalars(select(Cover)).all() == []


def test_rerun_keeps_the_users_choice(
    sessions: sessionmaker[Session], book: Path, store: CoverStore
) -> None:
    run_import(sessions, book, dry_run=False, covers=store)
    with sessions.begin() as db:
        covers = _covers(db, "Celeste")
        uploaded = Cover(
            entry_id=covers[0].entry_id,
            source="upload",
            url=None,
            original_hash="ab" * 32,
            original_file="x.png",
            width=960,
            height=720,
            method=CropMethod.MANUAL,
        )
        db.add(uploaded)
        covers.append(uploaded)
        set_current(covers, uploaded)

    again = run_import(sessions, book, dry_run=False, covers=store)

    assert again.counts["covers unchanged"] == 4
    assert "covers added" not in again.counts
    with sessions() as db:
        current = [c for c in _covers(db, "Celeste") if c.current]
        assert [c.source for c in current] == ["upload"]


def test_an_image_off_the_ratio_is_centre_cropped_and_flagged(
    sessions: sessionmaker[Session], make_xlsx: Any, row: Any, store: CoverStore
) -> None:
    path = make_xlsx({"2026": [row("Celeste")]}, images={"2026": [(2, png("red", (800, 300)))]})
    with sessions.begin() as db:
        import_spreadsheet(db, path, covers=store)

    with sessions() as db:
        (cover,) = _covers(db, "Celeste")
        assert cover.crop_box == [200, 0, 600, 300]
        assert cover.to_check
