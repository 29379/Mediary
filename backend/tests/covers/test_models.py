import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from mediary.covers.enums import CropMethod
from mediary.covers.models import Cover, set_current
from mediary.library.enums import Medium
from mediary.library.models import Entry, Work
from mediary.library.rules import new_entry


def cover(entry: Entry, digest: str, **values: object) -> Cover:
    return Cover(
        entry=entry,
        source="steam",
        url=f"https://example.test/{digest}.jpg",
        original_hash=digest,
        original_file=f"{digest}.jpg",
        width=460,
        height=215,
        method=CropMethod.SALIENCY,
        **values,
    )


def test_cover_round_trip_and_box(sessions: sessionmaker[Session]) -> None:
    with sessions() as db:
        entry = new_entry(Work(medium=Medium.GAME, original_title="Outer Wilds"))
        db.add(cover(entry, "aa", crop_box=[100, 0, 387, 215], score=0.6, to_check=True))
        db.add(cover(entry, "bb"))
        db.commit()

    with sessions() as db:
        stored = {c.original_hash: c for c in db.scalars(select(Cover))}
        assert stored["aa"].box == (100, 0, 387, 215)
        assert stored["aa"].method is CropMethod.SALIENCY
        assert stored["bb"].box == (0, 0, 460, 215)
        assert not stored["bb"].rejected and not stored["bb"].current
        to_check = db.scalars(select(Cover).where(Cover.to_check)).all()
        assert [c.original_hash for c in to_check] == ["aa"]


def test_one_original_hash_per_entry(sessions: sessionmaker[Session]) -> None:
    with sessions() as db:
        entry = new_entry(Work(medium=Medium.GAME, original_title="Outer Wilds"))
        db.add_all([cover(entry, "aa"), cover(entry, "aa")])
        with pytest.raises(IntegrityError):
            db.commit()


def test_deleting_the_entry_deletes_its_covers(sessions: sessionmaker[Session]) -> None:
    with sessions() as db:
        entry = new_entry(Work(medium=Medium.GAME, original_title="Outer Wilds"))
        db.add(cover(entry, "aa"))
        db.commit()
        db.delete(entry)
        db.commit()
        assert db.scalars(select(Cover)).all() == []


def test_set_current_leaves_exactly_one() -> None:
    entry = new_entry(Work(medium=Medium.GAME, original_title="Outer Wilds"))
    first = cover(entry, "aa", current=True)
    second = cover(entry, "bb", rejected=True)

    set_current([first, second], second)

    assert (first.current, second.current) == (False, True)
    assert not second.rejected
