from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from mediary.library.enums import CopyFormat, Medium
from mediary.library.models import Period, Platform
from mediary.library.seed import default_platform_names, seed_periods, seed_platforms


def test_seeding_platforms_is_idempotent(db: Session) -> None:
    db.add(Platform(name="PC"))
    db.flush()

    added = seed_platforms(db)
    db.flush()

    assert "PC" not in added
    assert len(default_platform_names()) == 20
    assert seed_platforms(db) == []
    assert db.scalar(select(func.count()).select_from(Platform)) == 20


def test_seeded_platforms_belong_to_their_medium(db: Session) -> None:
    """Round 4 (S26 note 4): films get film formats, which imply physical / digital."""
    seed_platforms(db)
    db.flush()
    rows = {p.name: p for p in db.scalars(select(Platform))}

    assert rows["Blu-ray"].fits(Medium.FILM) and rows["Blu-ray"].fits(Medium.TV)
    assert not rows["Blu-ray"].fits(Medium.GAME)
    assert rows["Blu-ray"].format is CopyFormat.PHYSICAL
    assert rows["E-book (file)"].format is CopyFormat.DIGITAL
    assert rows["PC"].fits(Medium.GAME) and rows["PC"].format is None
    assert not rows["Vinyl"].fits(Medium.BOOK)
    assert Platform(name="Anything").fits(Medium.ALBUM)  # no media = any medium


def test_seeding_periods_adds_the_buckets_and_dates_childhood(db: Session) -> None:
    """Round 3: Childhood ends 2015 (an imported undated one gets the date), 2016-2021 exists."""
    db.add(Period(name="Childhood"))
    db.flush()

    assert seed_periods(db) == ["Childhood", "2016-2021"]
    db.flush()

    periods = {p.name: (p.start_date, p.end_date) for p in db.scalars(select(Period))}
    assert periods == {
        "Childhood": (None, date(2015, 12, 31)),
        "2016-2021": (date(2016, 1, 1), date(2021, 12, 31)),
    }
    assert seed_periods(db) == []
