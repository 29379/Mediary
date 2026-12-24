"""SESSIONS to tidy in bulk on the IMPORT REVIEW page: finished / dropped with no PERIOD, or
with UNSPLIT ratings (24/12/2026, owner's request).

Only an undated SESSION counts as missing its PERIOD: a dated one follows its dates and can't
be given one by hand (README §5).
"""

from collections.abc import Sequence

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, joinedload

from mediary.library.enums import Status
from mediary.library.models import Entry, EntrySession, Work

PLAYED_TO_THE_END = (Status.FINISHED, Status.DROPPED)


def needs_period(session: EntrySession) -> bool:
    """Finished or dropped, undated and in no PERIOD."""
    return (
        session.status in PLAYED_TO_THE_END
        and session.period_id is None
        and session.start_date is None
        and session.finish_date is None
    )


def sessions_to_tidy(db: Session) -> Sequence[EntrySession]:
    """Every SESSION that needs a PERIOD or has UNSPLIT ratings, by MEDIUM, title, sequence."""
    statement = (
        select(EntrySession)
        .join(Entry, EntrySession.entry_id == Entry.id)
        .join(Work, Entry.work_id == Work.id)
        .where(
            or_(
                EntrySession.unsplit.is_(True),
                and_(
                    EntrySession.status.in_(PLAYED_TO_THE_END),
                    EntrySession.period_id.is_(None),
                    EntrySession.start_date.is_(None),
                    EntrySession.finish_date.is_(None),
                ),
            )
        )
        .options(joinedload(EntrySession.entry).joinedload(Entry.work))
        .order_by(Work.medium, Work.original_title, EntrySession.sequence)
    )
    return db.scalars(statement).unique().all()
