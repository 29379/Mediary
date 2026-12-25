"""one ❤️ per ENTRY per PERIOD

Stage 45 (ADR-0020): a PERIOD's favourites hold at most one SESSION of each ENTRY (marking
another session moves the ❤️). Where a PERIOD already has several of one ENTRY, the row of the
latest SESSION is kept at the lowest of their positions; the others are deleted and each
touched list is renumbered from 0. Down changes nothing (the merged rows are gone).

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-25 12:00:00
"""

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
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
    sa.column("sequence", sa.Integer),
)


def upgrade() -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.select(
            favourites.c.id,
            favourites.c.period_id,
            favourites.c.medium,
            favourites.c.position,
            sessions.c.entry_id,
            sessions.c.sequence,
        ).join(sessions, sessions.c.id == favourites.c.session_id)
    ).all()
    groups: dict[tuple[object, object], list[sa.Row[tuple[object, ...]]]] = {}
    for row in rows:
        groups.setdefault((row.period_id, row.entry_id), []).append(row)
    touched: set[tuple[object, object]] = set()
    removed = 0
    for group in groups.values():
        if len(group) < 2:
            continue
        kept = max(group, key=lambda row: row.sequence)
        position = min(row.position for row in group)
        connection.execute(
            favourites.update().where(favourites.c.id == kept.id).values(position=position)
        )
        others = [row.id for row in group if row.id != kept.id]
        connection.execute(favourites.delete().where(favourites.c.id.in_(others)))
        removed += len(others)
        touched.add((kept.period_id, kept.medium))
    for period_id, medium in touched:
        ids = connection.execute(
            sa.select(favourites.c.id)
            .where(favourites.c.period_id == period_id, favourites.c.medium == medium)
            .order_by(favourites.c.position)
        ).scalars()
        for position, favourite_id in enumerate(list(ids)):
            connection.execute(
                favourites.update().where(favourites.c.id == favourite_id).values(position=position)
            )
    if removed:
        log.info("merged %d duplicate ❤️ (one per entry per period)", removed)


def downgrade() -> None:
    pass
