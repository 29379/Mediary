"""Backlog sessions have no period (data only)

The owner's rule (20/12/2026, Q4, ADR-0007; README §5): a Backlog SESSION has no PERIOD, so the
per-period counts mean "played in". Automatic placement never gave one a PERIOD, but the
spreadsheet importer gave every Backlog row its sheet's PERIOD (123 sessions in 2026 alone).
This clears `period_id` on every Backlog SESSION. A ❤️ PERIOD FAVOURITE on a Backlog session
(only an import could make one) keeps its own PERIOD (`hof_period_favourites.period_id`); the
migration lists those in the log. Yearly PERIODS left with no session and no favourite are
deleted, as `mediary.library.service.prune_empty_yearly_periods` does.

Downgrade does nothing: which PERIOD each Backlog session had is not kept (a spreadsheet re-run
of an older version would set it again), and the deleted yearly periods were empty.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-21 12:00:00
"""

import logging
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger("alembic.runtime.migration")

sessions = sa.table(
    "sessions",
    sa.column("status", sa.String()),
    sa.column("period_id", sa.Uuid()),
    sa.column("updated_at", sa.DateTime()),
)


def upgrade() -> None:
    connection = op.get_bind()
    hearts = connection.execute(
        sa.text(
            "SELECT w.original_title, p.name FROM hof_period_favourites f"
            " JOIN sessions s ON s.id = f.session_id"
            " JOIN entries e ON e.id = s.entry_id"
            " JOIN works w ON w.id = e.work_id"
            " JOIN periods p ON p.id = f.period_id"
            " WHERE s.status = 'backlog' ORDER BY p.name, w.original_title"
        )
    ).all()
    for title, period in hearts:
        log.warning("0012: ❤️ %s is a Backlog session; its favourite keeps %s", title, period)
    cleared = connection.execute(
        sa.update(sessions)
        .where(sessions.c.status == "backlog", sessions.c.period_id.is_not(None))
        .values(period_id=None, updated_at=datetime.now(UTC).replace(tzinfo=None))
    ).rowcount
    pruned = connection.execute(
        sa.text(
            "DELETE FROM periods WHERE kind = 'yearly'"
            " AND id NOT IN (SELECT period_id FROM sessions WHERE period_id IS NOT NULL)"
            " AND id NOT IN (SELECT period_id FROM hof_period_favourites)"
        )
    ).rowcount
    log.info(
        "0012: cleared the PERIOD of %d Backlog sessions; %d favourites on Backlog sessions"
        " kept theirs; %d empty yearly periods deleted",
        cleared,
        len(hearts),
        pruned,
    )


def downgrade() -> None:
    pass
