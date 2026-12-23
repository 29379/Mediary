"""FRIENDS data (stage 41, ADR-0002): the `friends` table and separate `friend_*` tables

New tables only: friends (one per install UUID), friend_works / entries / sessions / owned
(COPIES and want lines) / hof / periods, all cascading from `friends`. My own tables are not
touched. Down drops them with every imported friend.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-23 21:20:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "friends",
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("install_id", sa.Uuid(), nullable=False),
        sa.Column("last_import_at", sa.DateTime(), nullable=True),
        sa.Column("last_exported_at", sa.DateTime(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_friends")),
        sa.UniqueConstraint("install_id", name=op.f("uq_friends_install_id")),
        sa.UniqueConstraint("name", name=op.f("uq_friends_name")),
    )
    op.create_table(
        "friend_periods",
        sa.Column("friend_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["friend_id"],
            ["friends.id"],
            name=op.f("fk_friend_periods_friend_id_friends"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_friend_periods")),
        sa.UniqueConstraint("friend_id", "name", name=op.f("uq_friend_periods_friend_id_name")),
    )
    with op.batch_alter_table("friend_periods", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_friend_periods_friend_id"), ["friend_id"], unique=False
        )

    op.create_table(
        "friend_works",
        sa.Column("friend_id", sa.Uuid(), nullable=False),
        sa.Column("remote_id", sa.Uuid(), nullable=False),
        sa.Column("remote_updated_at", sa.DateTime(), nullable=False),
        sa.Column(
            "medium",
            sa.Enum("game", "book", "film", "tv", "album", name="medium", native_enum=False),
            nullable=False,
        ),
        sa.Column("original_title", sa.String(), nullable=False),
        sa.Column("polish_title", sa.String(), nullable=True),
        sa.Column("release_date", sa.Date(), nullable=True),
        sa.Column(
            "release_precision",
            sa.Enum("day", "month", "year", "unknown", name="dateprecision", native_enum=False),
            nullable=False,
        ),
        sa.Column("length", sa.Double(), nullable=True),
        sa.Column("external_ids", sa.JSON(), nullable=False),
        sa.Column("local_work_id", sa.Uuid(), nullable=True),
        sa.Column("cover_original", sa.String(), nullable=True),
        sa.Column("cover_key", sa.String(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["friend_id"],
            ["friends.id"],
            name=op.f("fk_friend_works_friend_id_friends"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["local_work_id"],
            ["works.id"],
            name=op.f("fk_friend_works_local_work_id_works"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_friend_works")),
        sa.UniqueConstraint(
            "friend_id", "remote_id", name=op.f("uq_friend_works_friend_id_remote_id")
        ),
    )
    with op.batch_alter_table("friend_works", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_friend_works_friend_id"), ["friend_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_friend_works_local_work_id"), ["local_work_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_friend_works_medium"), ["medium"], unique=False)

    op.create_table(
        "friend_entries",
        sa.Column("friend_id", sa.Uuid(), nullable=False),
        sa.Column("remote_id", sa.Uuid(), nullable=False),
        sa.Column("remote_updated_at", sa.DateTime(), nullable=False),
        sa.Column("work_id", sa.Uuid(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["friend_id"],
            ["friends.id"],
            name=op.f("fk_friend_entries_friend_id_friends"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["work_id"],
            ["friend_works.id"],
            name=op.f("fk_friend_entries_work_id_friend_works"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_friend_entries")),
        sa.UniqueConstraint(
            "friend_id", "remote_id", name=op.f("uq_friend_entries_friend_id_remote_id")
        ),
        sa.UniqueConstraint("work_id", name=op.f("uq_friend_entries_work_id")),
    )
    with op.batch_alter_table("friend_entries", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_friend_entries_friend_id"), ["friend_id"], unique=False
        )

    op.create_table(
        "friend_owned",
        sa.Column("friend_id", sa.Uuid(), nullable=False),
        sa.Column("remote_id", sa.Uuid(), nullable=False),
        sa.Column("remote_updated_at", sa.DateTime(), nullable=False),
        sa.Column("entry_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("platform", sa.String(), nullable=False),
        sa.Column(
            "format",
            sa.Enum("physical", "digital", name="copyformat", native_enum=False),
            nullable=True,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["entry_id"],
            ["friend_entries.id"],
            name=op.f("fk_friend_owned_entry_id_friend_entries"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["friend_id"],
            ["friends.id"],
            name=op.f("fk_friend_owned_friend_id_friends"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_friend_owned")),
        sa.UniqueConstraint(
            "friend_id", "remote_id", name=op.f("uq_friend_owned_friend_id_remote_id")
        ),
    )
    with op.batch_alter_table("friend_owned", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_friend_owned_entry_id"), ["entry_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_friend_owned_friend_id"), ["friend_id"], unique=False)

    op.create_table(
        "friend_sessions",
        sa.Column("friend_id", sa.Uuid(), nullable=False),
        sa.Column("remote_id", sa.Uuid(), nullable=False),
        sa.Column("remote_updated_at", sa.DateTime(), nullable=False),
        sa.Column("entry_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "backlog",
                "in_progress",
                "paused",
                "finished",
                "dropped",
                name="status",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column(
            "start_precision",
            sa.Enum("day", "month", "year", "unknown", name="dateprecision", native_enum=False),
            nullable=False,
        ),
        sa.Column("finish_date", sa.Date(), nullable=True),
        sa.Column(
            "finish_precision",
            sa.Enum("day", "month", "year", "unknown", name="dateprecision", native_enum=False),
            nullable=False,
        ),
        sa.Column("period", sa.String(), nullable=True),
        sa.Column("quality", sa.Integer(), nullable=True),
        sa.Column("enjoyment", sa.Integer(), nullable=True),
        sa.Column("unsplit", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["entry_id"],
            ["friend_entries.id"],
            name=op.f("fk_friend_sessions_entry_id_friend_entries"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["friend_id"],
            ["friends.id"],
            name=op.f("fk_friend_sessions_friend_id_friends"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_friend_sessions")),
        sa.UniqueConstraint(
            "friend_id", "remote_id", name=op.f("uq_friend_sessions_friend_id_remote_id")
        ),
    )
    with op.batch_alter_table("friend_sessions", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_friend_sessions_entry_id"), ["entry_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_friend_sessions_friend_id"), ["friend_id"], unique=False
        )

    op.create_table(
        "friend_hof",
        sa.Column("friend_id", sa.Uuid(), nullable=False),
        sa.Column("remote_id", sa.Uuid(), nullable=False),
        sa.Column("remote_updated_at", sa.DateTime(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column(
            "medium",
            sa.Enum("game", "book", "film", "tv", "album", name="medium", native_enum=False),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("entry_id", sa.Uuid(), nullable=True),
        sa.Column("session_id", sa.Uuid(), nullable=True),
        sa.Column("period", sa.String(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["entry_id"],
            ["friend_entries.id"],
            name=op.f("fk_friend_hof_entry_id_friend_entries"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["friend_id"],
            ["friends.id"],
            name=op.f("fk_friend_hof_friend_id_friends"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["friend_sessions.id"],
            name=op.f("fk_friend_hof_session_id_friend_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_friend_hof")),
        sa.UniqueConstraint(
            "friend_id", "remote_id", name=op.f("uq_friend_hof_friend_id_remote_id")
        ),
    )
    with op.batch_alter_table("friend_hof", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_friend_hof_entry_id"), ["entry_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_friend_hof_friend_id"), ["friend_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_friend_hof_session_id"), ["session_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("friend_hof", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_friend_hof_session_id"))
        batch_op.drop_index(batch_op.f("ix_friend_hof_friend_id"))
        batch_op.drop_index(batch_op.f("ix_friend_hof_entry_id"))

    op.drop_table("friend_hof")
    with op.batch_alter_table("friend_sessions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_friend_sessions_friend_id"))
        batch_op.drop_index(batch_op.f("ix_friend_sessions_entry_id"))

    op.drop_table("friend_sessions")
    with op.batch_alter_table("friend_owned", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_friend_owned_friend_id"))
        batch_op.drop_index(batch_op.f("ix_friend_owned_entry_id"))

    op.drop_table("friend_owned")
    with op.batch_alter_table("friend_entries", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_friend_entries_friend_id"))

    op.drop_table("friend_entries")
    with op.batch_alter_table("friend_works", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_friend_works_medium"))
        batch_op.drop_index(batch_op.f("ix_friend_works_local_work_id"))
        batch_op.drop_index(batch_op.f("ix_friend_works_friend_id"))

    op.drop_table("friend_works")
    with op.batch_alter_table("friend_periods", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_friend_periods_friend_id"))

    op.drop_table("friend_periods")
    op.drop_table("friends")
