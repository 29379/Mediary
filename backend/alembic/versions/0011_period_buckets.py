"""period buckets: Childhood ends 2015, 2016-2021 added, 2022-2024 split by year (data only)

The owner's period rules (manual testing round 3, 20/12/2026; ADR-0004): Childhood covers
everything up to 31/12/2015, one bucket covers 2016-2021, and every year from 2022 is its own
PERIOD. The spreadsheet's "2022-2024" sheet has no dates, so its sessions are spread evenly over
2022, 2023 and 2024 in normalised-title order (the importer's `spread_years` does the same on a
re-run). A dated session goes to its date's year when that is 2022-2024. Each ❤️ moves with its
session, after the favourites already in the new year. The emptied "2022-2024" is deleted.

The values are frozen here on purpose; `library/defaults/periods.toml` + `mediary seed` keep
the buckets for new databases. Downgrade restores "2022-2024" and moves those sessions back;
Childhood keeps its end date and 2016-2021 stays (both harmless).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-20 20:00:00
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = "2022-2024"
YEARS = (2022, 2023, 2024)
MIDDLE = "2016-2021"

periods = sa.table(
    "periods",
    sa.column("id", sa.Uuid()),
    sa.column("name", sa.String()),
    sa.column("kind", sa.String()),
    sa.column("start_date", sa.Date()),
    sa.column("end_date", sa.Date()),
    sa.column("created_at", sa.DateTime()),
    sa.column("updated_at", sa.DateTime()),
)
sessions = sa.table(
    "sessions",
    sa.column("id", sa.Uuid()),
    sa.column("period_id", sa.Uuid()),
    sa.column("start_date", sa.Date()),
    sa.column("start_precision", sa.String()),
    sa.column("finish_date", sa.Date()),
    sa.column("finish_precision", sa.String()),
)
links = sa.table(
    "import_links",
    sa.column("session_id", sa.Uuid()),
    sa.column("importer", sa.String()),
    sa.column("source_key", sa.String()),
)
favourites = sa.table(
    "hof_period_favourites",
    sa.column("id", sa.Uuid()),
    sa.column("period_id", sa.Uuid()),
    sa.column("session_id", sa.Uuid()),
    sa.column("medium", sa.String()),
    sa.column("position", sa.Integer()),
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _period_id(conn: sa.Connection, name: str) -> uuid.UUID | None:
    return conn.scalar(sa.select(periods.c.id).where(periods.c.name == name))


def _ensure_period(
    conn: sa.Connection, name: str, kind: str, start: date | None, end: date | None
) -> uuid.UUID:
    found = _period_id(conn, name)
    if found is not None:
        return found
    new_id = uuid.uuid4()
    conn.execute(
        periods.insert().values(
            id=new_id,
            name=name,
            kind=kind,
            start_date=start,
            end_date=end,
            created_at=_now(),
            updated_at=_now(),
        )
    )
    return new_id


def _known_year(row: sa.Row[tuple[object, ...]]) -> int | None:
    for day, precision in (
        (row.finish_date, row.finish_precision),
        (row.start_date, row.start_precision),
    ):
        if isinstance(day, date) and precision != "unknown":
            return day.year
    return None


def _move_favourites(
    conn: sa.Connection, old: uuid.UUID, target: dict[uuid.UUID, uuid.UUID]
) -> None:
    """Each ❤️ of `old` follows its session to `target[session]`, after the ones already there."""
    rows = conn.execute(
        sa.select(favourites.c.id, favourites.c.session_id, favourites.c.medium)
        .where(favourites.c.period_id == old)
        .order_by(favourites.c.position)
    ).all()
    for row in rows:
        new_period = target[row.session_id]
        last = conn.scalar(
            sa.select(sa.func.max(favourites.c.position)).where(
                favourites.c.period_id == new_period, favourites.c.medium == row.medium
            )
        )
        conn.execute(
            favourites.update()
            .where(favourites.c.id == row.id)
            .values(period_id=new_period, position=(-1 if last is None else last) + 1)
        )


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(
        periods.update()
        .where(
            periods.c.name == "Childhood",
            periods.c.start_date.is_(None),
            periods.c.end_date.is_(None),
        )
        .values(end_date=date(2015, 12, 31), updated_at=_now())
    )
    _ensure_period(conn, MIDDLE, "custom", date(2016, 1, 1), date(2021, 12, 31))

    old = _period_id(conn, OLD)
    if old is None:
        return
    year_ids = {
        year: _ensure_period(conn, str(year), "yearly", date(year, 1, 1), date(year, 12, 31))
        for year in YEARS
    }
    rows = conn.execute(
        sa.select(
            sessions.c.id,
            sessions.c.start_date,
            sessions.c.start_precision,
            sessions.c.finish_date,
            sessions.c.finish_precision,
            links.c.source_key,
        )
        .select_from(
            sessions.outerjoin(
                links,
                sa.and_(links.c.session_id == sessions.c.id, links.c.importer == "spreadsheet"),
            )
        )
        .where(
            sa.or_(
                sessions.c.period_id == old,
                # A ❤️ stays on its list when its session moved away (K.5): spread it too.
                sessions.c.id.in_(
                    sa.select(favourites.c.session_id).where(favourites.c.period_id == old)
                ),
            )
        )
    ).all()
    in_old = set(conn.scalars(sa.select(sessions.c.id).where(sessions.c.period_id == old)))
    by_session = {}
    for row in rows:  # a session can have several links; keep its spreadsheet one
        if row.id not in by_session or row.source_key is not None:
            by_session[row.id] = row
    dated = {sid: _known_year(row) for sid, row in by_session.items()}
    target: dict[uuid.UUID, uuid.UUID] = {
        sid: year_ids[year] for sid, year in dated.items() if year in year_ids
    }
    spread = sorted(
        (sid for sid in by_session if sid not in target),
        key=lambda sid: (
            by_session[sid].source_key is None,
            by_session[sid].source_key or "",
            str(sid),
        ),
    )
    for index, sid in enumerate(spread):
        target[sid] = year_ids[YEARS[index * len(YEARS) // len(spread)]]
    for sid, period_id in target.items():
        if sid not in in_old:
            continue
        conn.execute(sessions.update().where(sessions.c.id == sid).values(period_id=period_id))
    _move_favourites(conn, old, target)
    conn.execute(periods.delete().where(periods.c.id == old))


def downgrade() -> None:
    conn = op.get_bind()
    year_ids = [pid for year in YEARS if (pid := _period_id(conn, str(year))) is not None]
    if not year_ids:
        return
    old = _ensure_period(conn, OLD, "custom", date(2022, 1, 1), date(2024, 12, 31))
    moved = conn.scalars(
        sa.select(links.c.session_id).where(
            links.c.importer == "spreadsheet", links.c.source_key.like(f"{OLD}:%")
        )
    ).all()
    for sid in moved:
        conn.execute(
            sessions.update()
            .where(sessions.c.id == sid, sessions.c.period_id.in_(year_ids))
            .values(period_id=old)
        )
        conn.execute(
            favourites.update()
            .where(favourites.c.session_id == sid, favourites.c.period_id.in_(year_ids))
            .values(period_id=old)
        )
    used = sa.union(
        sa.select(sessions.c.period_id).where(sessions.c.period_id.is_not(None)),
        sa.select(favourites.c.period_id),
    )
    conn.execute(periods.delete().where(periods.c.id.in_(year_ids), periods.c.id.not_in(used)))
