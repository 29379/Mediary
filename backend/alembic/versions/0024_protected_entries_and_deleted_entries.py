"""PROTECTED entries and DELETED ENTRIES (stage 48, ADR-0023): `entries.protected` and the
`deleted_entries` table

Every ENTRY that exists at this revision becomes protected (`protected = 1`): the owner has
confirmed them, and no automatic process may change them. This migration only adds: a column
(a plain ALTER TABLE; a batch rebuild of `entries` would drop a table others point at, see
0014 and 0019), its flag, and an empty table. No existing value changes (a raw UPDATE leaves
`updated_at` alone). Down drops the table and the column (the switches are lost).

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-25 22:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE entries ADD COLUMN protected BOOLEAN")
    op.execute("UPDATE entries SET protected = 1")
    op.create_table(
        "deleted_entries",
        sa.Column("entry_uuid", sa.Uuid(), nullable=False),
        sa.Column(
            "medium",
            sa.Enum("game", "book", "film", "tv", "album", name="medium", native_enum=False),
            nullable=False,
        ),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("keys", sa.JSON(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deleted_entries")),
    )


def downgrade() -> None:
    op.drop_table("deleted_entries")
    op.execute("ALTER TABLE entries DROP COLUMN protected")
