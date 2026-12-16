"""core data model

Revision ID: 0001
Revises:
Create Date: 2026-12-16 18:50:38.315962
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "custom_field_definitions",
        sa.Column(
            "medium",
            sa.Enum("game", "book", "film", "tv", "album", name="medium", native_enum=False),
            nullable=False,
        ),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column(
            "field_type",
            sa.Enum(
                "text",
                "number",
                "boolean",
                "choice",
                "date",
                name="customfieldtype",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("choices", sa.JSON(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_custom_field_definitions")),
        sa.UniqueConstraint("medium", "key", name=op.f("uq_custom_field_definitions_medium_key")),
    )
    op.create_table(
        "periods",
        sa.Column("name", sa.String(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum("yearly", "custom", name="periodkind", native_enum=False),
            nullable=False,
        ),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("start_date <= end_date", name=op.f("ck_periods_date_order")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_periods")),
        sa.UniqueConstraint("name", name=op.f("uq_periods_name")),
    )
    op.create_table(
        "platforms",
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_platforms")),
        sa.UniqueConstraint("name", name=op.f("uq_platforms_name")),
    )
    op.create_table(
        "tags",
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tags")),
        sa.UniqueConstraint("name", name=op.f("uq_tags_name")),
    )
    op.create_table(
        "works",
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
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_works")),
    )
    with op.batch_alter_table("works", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_works_medium"), ["medium"], unique=False)

    op.create_table(
        "entries",
        sa.Column("work_id", sa.Uuid(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=True),
        sa.Column("pin_position", sa.Integer(), nullable=True),
        sa.Column(
            "want",
            sa.Enum("physical", "digital", "either", "no", name="want", native_enum=False),
            nullable=False,
        ),
        sa.Column("custom_fields", sa.JSON(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("priority BETWEEN 1 AND 10", name=op.f("ck_entries_priority_range")),
        sa.ForeignKeyConstraint(
            ["work_id"], ["works.id"], name=op.f("fk_entries_work_id_works"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_entries")),
        sa.UniqueConstraint("work_id", name=op.f("uq_entries_work_id")),
    )
    op.create_table(
        "work_external_ids",
        sa.Column("work_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("value", sa.String(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["work_id"],
            ["works.id"],
            name=op.f("fk_work_external_ids_work_id_works"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_work_external_ids")),
        sa.UniqueConstraint("source", "value", name=op.f("uq_work_external_ids_source_value")),
    )
    with op.batch_alter_table("work_external_ids", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_work_external_ids_work_id"), ["work_id"], unique=False)

    op.create_table(
        "copies",
        sa.Column("entry_id", sa.Uuid(), nullable=False),
        sa.Column("platform_id", sa.Uuid(), nullable=False),
        sa.Column(
            "format",
            sa.Enum("physical", "digital", name="copyformat", native_enum=False),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["entry_id"],
            ["entries.id"],
            name=op.f("fk_copies_entry_id_entries"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["platform_id"], ["platforms.id"], name=op.f("fk_copies_platform_id_platforms")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_copies")),
    )
    with op.batch_alter_table("copies", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_copies_entry_id"), ["entry_id"], unique=False)

    op.create_table(
        "entry_tags",
        sa.Column("entry_id", sa.Uuid(), nullable=False),
        sa.Column("tag_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["entry_id"],
            ["entries.id"],
            name=op.f("fk_entry_tags_entry_id_entries"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tag_id"], ["tags.id"], name=op.f("fk_entry_tags_tag_id_tags"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("entry_id", "tag_id", name=op.f("pk_entry_tags")),
    )
    op.create_table(
        "hof_all_time",
        sa.Column(
            "medium",
            sa.Enum("game", "book", "film", "tv", "album", name="medium", native_enum=False),
            nullable=False,
        ),
        sa.Column("entry_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["entry_id"],
            ["entries.id"],
            name=op.f("fk_hof_all_time_entry_id_entries"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_hof_all_time")),
        sa.UniqueConstraint("entry_id", name=op.f("uq_hof_all_time_entry_id")),
    )
    with op.batch_alter_table("hof_all_time", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_hof_all_time_medium"), ["medium"], unique=False)

    op.create_table(
        "sessions",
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
        sa.Column("period_id", sa.Uuid(), nullable=True),
        sa.Column("quality", sa.Integer(), nullable=True),
        sa.Column("enjoyment", sa.Integer(), nullable=True),
        sa.Column("unsplit", sa.Boolean(), nullable=False),
        sa.Column("progress", sa.Double(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("enjoyment BETWEEN 1 AND 10", name=op.f("ck_sessions_enjoyment_range")),
        sa.CheckConstraint("quality BETWEEN 1 AND 10", name=op.f("ck_sessions_quality_range")),
        sa.ForeignKeyConstraint(
            ["entry_id"],
            ["entries.id"],
            name=op.f("fk_sessions_entry_id_entries"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["period_id"],
            ["periods.id"],
            name=op.f("fk_sessions_period_id_periods"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sessions")),
        sa.UniqueConstraint("entry_id", "sequence", name=op.f("uq_sessions_entry_id_sequence")),
    )
    with op.batch_alter_table("sessions", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_sessions_period_id"), ["period_id"], unique=False)

    op.create_table(
        "hof_period_favourites",
        sa.Column("period_id", sa.Uuid(), nullable=False),
        sa.Column(
            "medium",
            sa.Enum("game", "book", "film", "tv", "album", name="medium", native_enum=False),
            nullable=False,
        ),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["period_id"],
            ["periods.id"],
            name=op.f("fk_hof_period_favourites_period_id_periods"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["sessions.id"],
            name=op.f("fk_hof_period_favourites_session_id_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_hof_period_favourites")),
        sa.UniqueConstraint(
            "period_id", "session_id", name=op.f("uq_hof_period_favourites_period_id_session_id")
        ),
    )
    op.create_table(
        "imported_scores",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("value", sa.Double(), nullable=False),
        sa.Column("scale_min", sa.Double(), nullable=False),
        sa.Column("scale_max", sa.Double(), nullable=False),
        sa.Column("rated_on", sa.Date(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["sessions.id"],
            name=op.f("fk_imported_scores_session_id_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_imported_scores")),
    )
    with op.batch_alter_table("imported_scores", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_imported_scores_session_id"), ["session_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("imported_scores", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_imported_scores_session_id"))

    op.drop_table("imported_scores")
    op.drop_table("hof_period_favourites")
    with op.batch_alter_table("sessions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_sessions_period_id"))

    op.drop_table("sessions")
    with op.batch_alter_table("hof_all_time", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_hof_all_time_medium"))

    op.drop_table("hof_all_time")
    op.drop_table("entry_tags")
    with op.batch_alter_table("copies", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_copies_entry_id"))

    op.drop_table("copies")
    with op.batch_alter_table("work_external_ids", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_work_external_ids_work_id"))

    op.drop_table("work_external_ids")
    op.drop_table("entries")
    with op.batch_alter_table("works", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_works_medium"))

    op.drop_table("works")
    op.drop_table("tags")
    op.drop_table("platforms")
    op.drop_table("periods")
    op.drop_table("custom_field_definitions")
