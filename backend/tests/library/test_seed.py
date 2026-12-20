from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from mediary.library.models import Period, Platform
from mediary.library.seed import default_platform_names, seed_periods, seed_platforms


def test_seeding_platforms_is_idempotent(db: Session) -> None:
    db.add(Platform(name="PC"))
    db.flush()

    added = seed_platforms(db)
    db.flush()

    assert "PC" not in added
    assert len(default_platform_names()) == 8
    assert seed_platforms(db) == []
    assert db.scalar(select(func.count()).select_from(Platform)) == 8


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
