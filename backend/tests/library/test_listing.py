"""`library.listing` helpers that need no database."""

import uuid

from mediary.library.listing import is_period_favourite
from mediary.library.models import Entry, EntrySession


def _entry(*session_ids: uuid.UUID) -> Entry:
    return Entry(sessions=[EntrySession(id=session_id) for session_id in session_ids])


def test_a_heart_counts_in_all_periods_and_only_in_its_own_period() -> None:
    """ADR-0026."""
    first, second = uuid.uuid4(), uuid.uuid4()
    p2025, p2026 = uuid.uuid4(), uuid.uuid4()
    favourites = {first: frozenset({p2025})}
    entry = _entry(first, second)

    assert is_period_favourite(entry, favourites, None)
    assert is_period_favourite(entry, favourites, p2025)
    assert not is_period_favourite(entry, favourites, p2026)
    assert not is_period_favourite(_entry(second), favourites, None)
