"""a ❤️ follows its session's PERIOD

Stage 49 (ADR-0025): a ❤️ row whose SESSION is in another PERIOD than the row (a session moved
before stage 49) leaves that PERIOD. A 🏆 ENTRY's row moves to the end of the session's PERIOD
(dropped when the ENTRY already has a ❤️ there); every other row is deleted. Rows of sessions
with no PERIOD are left alone (an imported Backlog row's ❤️ names its sheet's PERIOD, stage 30).
Each touched list is renumbered from 0. Down changes nothing (the removed rows are gone).

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-25 23:00:00
"""

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger("alembic.runtime.migration")

favourites = sa.table(
    "hof_period_favourites",
    sa.column("id", sa.Uuid),
    sa.column("period_id", sa.Uuid),
    sa.column("medium", sa.String),
    sa.column("session_id", sa.Uuid),
    sa.column("position", sa.Integer),
)
sessions = sa.table(
    "sessions",
    sa.column("id", sa.Uuid),
    sa.column("entry_id", sa.Uuid),
    sa.column("period_id", sa.Uuid),
)
all_time = sa.table("hof_all_time", sa.column("entry_id", sa.Uuid))


def _entry_periods(connection: sa.Connection) -> set[tuple[object, object]]:
    """(ENTRY, PERIOD) pairs that hold a ❤️ now."""
    rows = connection.execute(
        sa.select(sessions.c.entry_id, favourites.c.period_id).join(
            sessions, sessions.c.id == favourites.c.session_id
        )
    )
    return {(row.entry_id, row.period_id) for row in rows}


def _renumber(connection: sa.Connection, period_id: object, medium: object) -> None:
    ids = connection.execute(
        sa.select(favourites.c.id)
        .where(favourites.c.period_id == period_id, favourites.c.medium == medium)
        .order_by(favourites.c.position)
    ).scalars()
    for position, favourite_id in enumerate(list(ids)):
        connection.execute(
            favourites.update().where(favourites.c.id == favourite_id).values(position=position)
        )


def upgrade() -> None:
    connection = op.get_bind()
    stray = connection.execute(
        sa.select(
            favourites.c.id,
            favourites.c.period_id,
            favourites.c.medium,
            sessions.c.entry_id,
            sessions.c.period_id.label("session_period_id"),
        )
        .join(sessions, sessions.c.id == favourites.c.session_id)
        .where(
            sessions.c.period_id.is_not(None),
            sessions.c.period_id != favourites.c.period_id,
        )
        .order_by(favourites.c.period_id, favourites.c.position)
    ).all()
    if not stray:
        return
    all_timers = set(connection.execute(sa.select(all_time.c.entry_id)).scalars())
    held = _entry_periods(connection)
    touched: set[tuple[object, object]] = set()
    moved = removed = 0
    for row in stray:
        touched.add((row.period_id, row.medium))
        target = (row.entry_id, row.session_period_id)
        if row.entry_id in all_timers and target not in held:
            length = connection.execute(
                sa.select(sa.func.count())
                .select_from(favourites)
                .where(
                    favourites.c.period_id == row.session_period_id,
                    favourites.c.medium == row.medium,
                )
            ).scalar_one()
            connection.execute(
                favourites.update()
                .where(favourites.c.id == row.id)
                .values(period_id=row.session_period_id, position=length)
            )
            held.add(target)
            touched.add((row.session_period_id, row.medium))
            moved += 1
        else:
            connection.execute(favourites.delete().where(favourites.c.id == row.id))
            removed += 1
    for period_id, medium in touched:
        _renumber(connection, period_id, medium)
    log.info("❤️ left on a PERIOD its session moved out of: %d moved, %d removed", moved, removed)


def downgrade() -> None:
    pass
