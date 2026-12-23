"""VISIBILITY and TOMBSTONES (stage 40): `entries.hidden_from_friends`, the `tombstones` log
and its AFTER DELETE triggers

`hidden_from_friends` is added with a plain ALTER TABLE (a batch rebuild of `entries` would
drop a table that sessions, copies and want lines point at; see 0014). The triggers log every
deleted entry, session, copy, want line and HALL OF FAME row, also deletes made by ON DELETE
CASCADE. Deletions before this revision are not logged (no FRIENDS FILE existed). Down drops
the triggers, the log and the column (hidden flags are lost).

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-23 20:50:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copy of mediary.friends.models.LOGGED_TABLES at this revision.
LOGGED = {
    "entries": "entry",
    "sessions": "session",
    "copies": "copy",
    "want_lines": "want_line",
    "hof_all_time": "all_time",
    "hof_period_favourites": "period_favourite",
}


def _trigger(table: str, kind: str) -> str:
    return (
        f"CREATE TRIGGER IF NOT EXISTS trg_{table}_tombstone AFTER DELETE ON {table} BEGIN "
        "INSERT INTO tombstones (id, created_at, updated_at, kind, entity_id, deleted_at) "
        f"VALUES (lower(hex(randomblob(16))), datetime('now'), datetime('now'), '{kind}', "
        "OLD.id, datetime('now')); END"
    )


def upgrade() -> None:
    op.create_table(
        "tombstones",
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tombstones")),
    )
    op.create_index(op.f("ix_tombstones_kind"), "tombstones", ["kind"], unique=False)
    op.execute("ALTER TABLE entries ADD COLUMN hidden_from_friends BOOLEAN DEFAULT 0 NOT NULL")
    for table, kind in LOGGED.items():
        op.execute(_trigger(table, kind))


def downgrade() -> None:
    for table in LOGGED:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_tombstone")
    op.execute("ALTER TABLE entries DROP COLUMN hidden_from_friends")
    op.drop_index(op.f("ix_tombstones_kind"), table_name="tombstones")
    op.drop_table("tombstones")
