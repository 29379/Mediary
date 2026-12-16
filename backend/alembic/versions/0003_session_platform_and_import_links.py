"""session platform and import links

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-16 19:09:44.217500
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "import_links",
        sa.Column("importer", sa.String(), nullable=False),
        sa.Column("source_key", sa.String(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["sessions.id"],
            name=op.f("fk_import_links_session_id_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_links")),
        sa.UniqueConstraint(
            "importer", "source_key", name=op.f("uq_import_links_importer_source_key")
        ),
    )
    with op.batch_alter_table("import_links", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_import_links_session_id"), ["session_id"], unique=False
        )

    with op.batch_alter_table("sessions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("platform_id", sa.Uuid(), nullable=True))
        batch_op.create_index(batch_op.f("ix_sessions_platform_id"), ["platform_id"], unique=False)
        batch_op.create_foreign_key(
            batch_op.f("fk_sessions_platform_id_platforms"),
            "platforms",
            ["platform_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("sessions", schema=None) as batch_op:
        batch_op.drop_constraint(
            batch_op.f("fk_sessions_platform_id_platforms"), type_="foreignkey"
        )
        batch_op.drop_index(batch_op.f("ix_sessions_platform_id"))
        batch_op.drop_column("platform_id")

    with op.batch_alter_table("import_links", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_import_links_session_id"))

    op.drop_table("import_links")
