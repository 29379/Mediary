"""the album "Digital (music files)" format is seeded

Beta round (K.25, 24/12/2026): albums had no seeded digital format; the RYM import added
"Digital (music files)" only when a MP3 / FLAC row needed it. It is now in
`mediary/library/defaults/platforms.toml`, and this migration adds it to an existing database
when missing (a database the RYM import already gave it is left alone). Down removes it when
no COPY, SESSION or want line uses it.

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-24 12:00:00
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = "Digital (music files)"

platforms = sa.table(
    "platforms",
    sa.column("id", sa.Uuid),
    sa.column("name", sa.String),
    sa.column("media", sa.JSON),
    sa.column("format", sa.String),
    sa.column("kind", sa.String),
    sa.column("drm_free", sa.Boolean),
    sa.column("created_at", sa.DateTime),
    sa.column("updated_at", sa.DateTime),
)


def upgrade() -> None:
    connection = op.get_bind()
    if connection.execute(sa.select(platforms.c.id).where(platforms.c.name == NAME)).first():
        return
    now = datetime.now(UTC).replace(tzinfo=None)
    op.bulk_insert(
        platforms,
        [
            {
                "id": uuid.uuid4(),
                "name": NAME,
                "media": ["album"],
                "format": "digital",
                "kind": "format",
                "drm_free": False,
                "created_at": now,
                "updated_at": now,
            }
        ],
    )


def downgrade() -> None:
    used = sa.union(
        sa.select(sa.column("platform_id")).select_from(sa.table("copies")),
        sa.select(sa.column("platform_id"))
        .select_from(sa.table("sessions"))
        .where(sa.column("platform_id").is_not(None)),
        sa.select(sa.column("platform_id")).select_from(sa.table("want_lines")),
    )
    op.get_bind().execute(
        platforms.delete().where(platforms.c.name == NAME, platforms.c.id.not_in(used))
    )
