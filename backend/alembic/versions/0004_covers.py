"""covers

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-16 20:08:37.901916
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "covers",
        sa.Column("entry_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("url", sa.String(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.Column("original_hash", sa.String(), nullable=False),
        sa.Column("original_file", sa.String(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("crop_box", sa.JSON(), nullable=True),
        sa.Column(
            "method",
            sa.Enum(
                "none",
                "face",
                "saliency",
                "entropy",
                "manual",
                name="cropmethod",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("score", sa.Double(), nullable=True),
        sa.Column("derivative_key", sa.String(), nullable=True),
        sa.Column("rejected", sa.Boolean(), nullable=False),
        sa.Column("current", sa.Boolean(), nullable=False),
        sa.Column("to_check", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["entry_id"],
            ["entries.id"],
            name=op.f("fk_covers_entry_id_entries"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_covers")),
        sa.UniqueConstraint(
            "entry_id", "original_hash", name=op.f("uq_covers_entry_id_original_hash")
        ),
    )
    with op.batch_alter_table("covers", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_covers_original_hash"), ["original_hash"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_covers_to_check"), ["to_check"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("covers", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_covers_to_check"))
        batch_op.drop_index(batch_op.f("ix_covers_original_hash"))

    op.drop_table("covers")
