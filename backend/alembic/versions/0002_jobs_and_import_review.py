"""jobs and import review

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-16 19:00:15.807760
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "import_review_items",
        sa.Column("importer", sa.String(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum("match", "conflict", name="reviewkind", native_enum=False),
            nullable=False,
        ),
        sa.Column("source_key", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("candidates", sa.JSON(), nullable=False),
        sa.Column(
            "state",
            sa.Enum(
                "open", "confirmed", "picked", "unmatched", name="reviewstate", native_enum=False
            ),
            nullable=False,
        ),
        sa.Column("choice", sa.JSON(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_review_items")),
        sa.UniqueConstraint(
            "importer",
            "kind",
            "source_key",
            name=op.f("uq_import_review_items_importer_kind_source_key"),
        ),
    )
    with op.batch_alter_table("import_review_items", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_import_review_items_state"), ["state"], unique=False)

    op.create_table(
        "jobs",
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "queued", "running", "succeeded", "failed", name="jobstatus", native_enum=False
            ),
            nullable=False,
        ),
        sa.Column("progress", sa.Double(), nullable=False),
        sa.Column("message", sa.String(), nullable=True),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jobs")),
    )
    with op.batch_alter_table("jobs", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_jobs_kind"), ["kind"], unique=False)
        batch_op.create_index(batch_op.f("ix_jobs_status"), ["status"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("jobs", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_jobs_status"))
        batch_op.drop_index(batch_op.f("ix_jobs_kind"))

    op.drop_table("jobs")
    with op.batch_alter_table("import_review_items", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_import_review_items_state"))

    op.drop_table("import_review_items")
