"""A small synthetic games library for the dashboard tests.

Periods: Childhood (undated), 2025, 2026. Ratings are stored half stars (1-10).

| game    | release | sessions (status, period, quality, enjoyment)          | HoF            |
|---------|---------|--------------------------------------------------------|----------------|
| Alpha   | 2019    | finished 2025 (10, 10), finished 1 Mar, LENGTH 30 h     | 🏆 #1, has a cover |
| Bravo   | 2019    | finished Childhood (6, 8); replay dropped 2026 (2, 2)   | ❤️ Childhood   |
| Charlie | 2019    | finished 2025 (8, 8) UNSPLIT, finished 15 Jan           |                |
| Delta   | 2019    | in progress 2026 (-, 6)                                 |                |
| Echo    | 2020    | backlog, no period, LENGTH 10 h                         |                |
| Foxtrot | unknown | finished 2025 (4, 9), LENGTH 20 h                       |                |
| Golf    | 2019    | dropped 2025 (3, 3), PROGRESS 5 h                       |                |
"""

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from mediary.covers.enums import CropMethod
from mediary.covers.models import Cover
from mediary.hall_of_fame.models import AllTimeItem, PeriodFavourite
from mediary.library.enums import DatePrecision, Medium, PeriodKind, Status
from mediary.library.models import Entry, EntrySession, Period, Work

COVER_KEY = "c" * 64


@dataclass(frozen=True)
class Seeded:
    periods: dict[str, uuid.UUID]
    entries: dict[str, uuid.UUID]
    sessions: dict[str, uuid.UUID]  # "Bravo" = its first session, "Bravo 2" its replay


def _game(title: str, year: int | None, length: float | None = None) -> Work:
    return Work(
        medium=Medium.GAME,
        original_title=title,
        release_date=None if year is None else date(year, 1, 1),
        release_precision=DatePrecision.UNKNOWN if year is None else DatePrecision.YEAR,
        length=length,
    )


def _session(
    sequence: int,
    status: Status,
    period: Period | None,
    quality: int | None = None,
    enjoyment: int | None = None,
    **fields: object,
) -> EntrySession:
    return EntrySession(
        sequence=sequence,
        status=status,
        period=period,
        quality=quality,
        enjoyment=enjoyment,
        **fields,
    )


def seed_library(db: Session, suffix: str = "") -> Seeded:
    """`suffix` goes on the period names, so the library can be seeded more than once."""
    childhood = Period(name="Childhood" + suffix, kind=PeriodKind.CUSTOM)
    y2025 = Period(
        name="2025" + suffix,
        kind=PeriodKind.YEARLY,
        start_date=date(2025, 1, 1),
        end_date=date(2025, 12, 31),
    )
    y2026 = Period(
        name="2026" + suffix,
        kind=PeriodKind.YEARLY,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )
    entries = {
        "Alpha": Entry(
            work=_game("Alpha", 2019, 30),
            sessions=[
                _session(
                    1,
                    Status.FINISHED,
                    y2025,
                    10,
                    10,
                    finish_date=date(2025, 3, 1),
                    finish_precision=DatePrecision.DAY,
                )
            ],
        ),
        "Bravo": Entry(
            work=_game("Bravo", 2019),
            sessions=[
                _session(1, Status.FINISHED, childhood, 6, 8),
                _session(2, Status.DROPPED, y2026, 2, 2),
            ],
        ),
        "Charlie": Entry(
            work=_game("Charlie", 2019),
            sessions=[
                _session(
                    1,
                    Status.FINISHED,
                    y2025,
                    8,
                    8,
                    unsplit=True,
                    finish_date=date(2025, 1, 15),
                    finish_precision=DatePrecision.DAY,
                )
            ],
        ),
        "Delta": Entry(
            work=_game("Delta", 2019), sessions=[_session(1, Status.IN_PROGRESS, y2026, None, 6)]
        ),
        "Echo": Entry(work=_game("Echo", 2020, 10), sessions=[_session(1, Status.BACKLOG, None)]),
        "Foxtrot": Entry(
            work=_game("Foxtrot", None, 20), sessions=[_session(1, Status.FINISHED, y2025, 4, 9)]
        ),
        "Golf": Entry(
            work=_game("Golf", 2019),
            sessions=[_session(1, Status.DROPPED, y2025, 3, 3, progress=5.0)],
        ),
    }
    db.add_all([childhood, y2025, y2026, *entries.values()])
    db.flush()
    bravo_first = entries["Bravo"].sessions[0]
    db.add_all(
        [
            AllTimeItem(medium=Medium.GAME, entry_id=entries["Alpha"].id, position=0),
            PeriodFavourite(
                period_id=childhood.id, medium=Medium.GAME, session_id=bravo_first.id, position=0
            ),
            Cover(
                entry_id=entries["Alpha"].id,
                source="upload",
                original_hash="a" * 64,
                original_file="a.png",
                width=4,
                height=3,
                method=CropMethod.MANUAL,
                derivative_key=COVER_KEY,
                current=True,
            ),
        ]
    )
    db.flush()
    sessions = {title: entry.sessions[0].id for title, entry in entries.items()}
    sessions["Bravo 2"] = entries["Bravo"].sessions[1].id
    return Seeded(
        periods={p.name: p.id for p in (childhood, y2025, y2026)},
        entries={title: entry.id for title, entry in entries.items()},
        sessions=sessions,
    )
