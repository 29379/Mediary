"""Imports every model module so Base.metadata knows all tables (Alembic, tests)."""

from sqlalchemy import MetaData

from mediary.db.base import Base


def load_metadata() -> MetaData:
    import mediary.covers.models
    import mediary.dashboards.models
    import mediary.friends.models
    import mediary.hall_of_fame.models
    import mediary.imports.links
    import mediary.imports.review
    import mediary.jobs.models
    import mediary.library.deletions
    import mediary.library.models
    import mediary.preferences.models
    import mediary.shopping.models
    import mediary.side_datasets.models
    import mediary.tierlists.models
    import mediary.views.models  # noqa: F401

    return Base.metadata
