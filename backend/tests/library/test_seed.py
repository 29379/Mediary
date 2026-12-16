from sqlalchemy import func, select
from sqlalchemy.orm import Session

from mediary.library.models import Platform
from mediary.library.seed import default_platform_names, seed_platforms


def test_seeding_platforms_is_idempotent(db: Session) -> None:
    db.add(Platform(name="PC"))
    db.flush()

    added = seed_platforms(db)
    db.flush()

    assert "PC" not in added
    assert len(default_platform_names()) == 8
    assert seed_platforms(db) == []
    assert db.scalar(select(func.count()).select_from(Platform)) == 8
