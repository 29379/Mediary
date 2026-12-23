"""platforms per medium, with an implied copy format

Manual testing round 4 (S26 note 4, 23/12/2026): films offered game consoles as PLATFORMS.
Each PLATFORM now lists the MEDIUMS it is for (`media`, JSON; empty = any) and may imply the
COPY format (`format`: a Blu-ray is physical, an e-book file digital; NULL = the copy picks it,
as a PC game can be boxed or digital).

Every PLATFORM that exists before this migration is a game platform (only games had sources,
the spreadsheet and the Steam import before stage 26), so it gets `["game"]`. The film / TV,
book and album formats are added (by name, when missing). The list matches
`mediary/library/defaults/platforms.toml` (a test keeps the two equal). Down drops the columns
and the added formats that no COPY or SESSION uses.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-23 15:00:00
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCREEN = ["film", "tv"]
NEW_PLATFORMS: list[tuple[str, list[str], str]] = [
    ("Digital (files)", _SCREEN, "digital"),
    ("Digital (store)", _SCREEN, "digital"),
    ("VHS", _SCREEN, "physical"),
    ("DVD", _SCREEN, "physical"),
    ("Blu-ray", _SCREEN, "physical"),
    ("Blu-ray 4K", _SCREEN, "physical"),
    ("Hardback", ["book"], "physical"),
    ("Paperback", ["book"], "physical"),
    ("E-book (licence)", ["book"], "digital"),
    ("E-book (file)", ["book"], "digital"),
    ("CD", ["album"], "physical"),
    ("Vinyl", ["album"], "physical"),
]

platforms = sa.table(
    "platforms",
    sa.column("id", sa.Uuid),
    sa.column("name", sa.String),
    sa.column("media", sa.JSON),
    sa.column("format", sa.String),
    sa.column("created_at", sa.DateTime),
    sa.column("updated_at", sa.DateTime),
)


def _columns(connection: sa.Connection) -> set[str]:
    return {column["name"] for column in sa.inspect(connection).get_columns("platforms")}


def upgrade() -> None:
    # Plain ALTER TABLE, never a batch rebuild: rebuilding `platforms` drops the table that
    # copies and sessions point at, which SQLite refuses with foreign keys on (round 4 retest,
    # 23/12/2026). A database a failed earlier run left with the columns gets them re-added.
    connection = op.get_bind()
    present = _columns(connection)
    for name in ("format", "media"):
        if name in present:
            op.execute(f"ALTER TABLE platforms DROP COLUMN {name}")
    op.add_column(
        "platforms",
        sa.Column("media", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )
    op.add_column(
        "platforms",
        sa.Column(
            "format",
            sa.Enum("physical", "digital", name="copyformat", native_enum=False),
            nullable=True,
        ),
    )
    connection.execute(platforms.update().values(media=["game"]))

    existing = set(connection.execute(sa.select(platforms.c.name)).scalars())
    now = datetime.now(UTC).replace(tzinfo=None)
    rows = [
        {
            "id": uuid.uuid4(),
            "name": name,
            "media": media,
            "format": fmt,
            "created_at": now,
            "updated_at": now,
        }
        for name, media, fmt in NEW_PLATFORMS
        if name not in existing
    ]
    if rows:
        op.bulk_insert(platforms, rows)


def downgrade() -> None:
    connection = op.get_bind()
    used = sa.union(
        sa.select(sa.column("platform_id")).select_from(sa.table("copies")),
        sa.select(sa.column("platform_id"))
        .select_from(sa.table("sessions"))
        .where(sa.column("platform_id").is_not(None)),
    )
    # Only the formats this migration added: a same-named platform that existed is a game one.
    new_names = {name for name, _, _ in NEW_PLATFORMS}
    added = [
        row.id
        for row in connection.execute(
            sa.select(platforms.c.id, platforms.c.name, platforms.c.media).where(
                platforms.c.id.not_in(used)
            )
        )
        if row.name in new_names and row.media != ["game"]
    ]
    if added:
        connection.execute(platforms.delete().where(platforms.c.id.in_(added)))
    op.execute("ALTER TABLE platforms DROP COLUMN format")
    op.execute("ALTER TABLE platforms DROP COLUMN media")
