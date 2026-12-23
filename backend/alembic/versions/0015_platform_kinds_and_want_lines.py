"""platform kinds, stores and WANT lines

Stage 31 (ADR-0004, owner's decision 20/12/2026): WANT becomes a list of lines like COPIES
(ENTRY + PLATFORM + physical | digital; no lines = not wanted, "either" = two lines), and
PLATFORMS get a `kind` (platform / format / hardware / store), a `drm_free` flag and, for
hardware, `hardware_state` (owned / wanted).

Up:
- a platform with an implied format (the round-4 film / book / album formats) becomes a
  `format`; the rest stay `platform`;
- the stores Steam, GOG (DRM-free) and Epic Games Store become `store` platforms implying
  digital (an existing "Steam", made by the Steam import, is converted, not doubled);
- the "Any platform" PLATFORM is added (kind platform, any MEDIUM, no implied format);
- every old WANT value becomes lines on "Any platform": physical → one physical line,
  digital → one digital line, either → both; no → none. Then `entries.want` is dropped.

Down puts `entries.want` back from the lines (only physical → physical, only digital →
digital, both → either; the PLATFORMS are lost), drops `want_lines`, deletes the seeded
stores and "Any platform" when nothing uses them, and drops the new columns.

Plain ALTER TABLE only, never a batch rebuild: rebuilding `entries` or `platforms` drops a
table that others point at, which SQLite refuses with foreign keys on (see 0014).

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-23 16:00:00
"""

import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger("alembic.runtime.migration")

ANY_PLATFORM = "Any platform"
# (name, DRM-free); the same as the stores in mediary/library/defaults/platforms.toml.
STORES: list[tuple[str, bool]] = [("Steam", False), ("GOG", True), ("Epic Games Store", False)]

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
entries = sa.table("entries", sa.column("id", sa.Uuid), sa.column("want", sa.String))
want_lines = sa.table(
    "want_lines",
    sa.column("id", sa.Uuid),
    sa.column("entry_id", sa.Uuid),
    sa.column("platform_id", sa.Uuid),
    sa.column("format", sa.String),
    sa.column("created_at", sa.DateTime),
    sa.column("updated_at", sa.DateTime),
)
copies = sa.table("copies", sa.column("platform_id", sa.Uuid), sa.column("format", sa.String))

# An old WANT value → the formats of its lines.
LINES_OF_WANT: dict[str, tuple[str, ...]] = {
    "physical": ("physical",),
    "digital": ("digital",),
    "either": ("physical", "digital"),
}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _platform_id(connection: sa.Connection, name: str) -> uuid.UUID | None:
    found: uuid.UUID | None = connection.execute(
        sa.select(platforms.c.id).where(platforms.c.name == name)
    ).scalar_one_or_none()
    return found


def _add_platform(connection: sa.Connection, **values: object) -> uuid.UUID:
    new_id = uuid.uuid4()
    now = _now()
    connection.execute(
        platforms.insert().values(id=new_id, created_at=now, updated_at=now, **values)
    )
    return new_id


def upgrade() -> None:
    connection = op.get_bind()
    op.add_column(
        "platforms",
        sa.Column(
            "kind",
            sa.Enum(
                "platform", "format", "hardware", "store", name="platformkind", native_enum=False
            ),
            server_default=sa.text("'platform'"),
            nullable=False,
        ),
    )
    op.add_column(
        "platforms",
        sa.Column("drm_free", sa.Boolean(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "platforms",
        sa.Column(
            "hardware_state",
            sa.Enum("owned", "wanted", name="hardwarestate", native_enum=False),
            nullable=True,
        ),
    )
    connection.execute(
        platforms.update().where(platforms.c.format.is_not(None)).values(kind="format")
    )
    for name, drm_free in STORES:
        store_id = _platform_id(connection, name)
        if store_id is None:
            _add_platform(
                connection,
                name=name,
                media=["game"],
                format="digital",
                kind="store",
                drm_free=drm_free,
            )
        else:
            connection.execute(
                platforms.update()
                .where(platforms.c.id == store_id)
                .values(kind="store", format="digital", drm_free=drm_free)
            )
            # A store implies digital, so its copies are digital (the Steam import's are).
            connection.execute(
                copies.update().where(copies.c.platform_id == store_id).values(format="digital")
            )
    any_id = _platform_id(connection, ANY_PLATFORM) or _add_platform(
        connection, name=ANY_PLATFORM, media=[], format=None, kind="platform", drm_free=False
    )

    op.create_table(
        "want_lines",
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
            name=op.f("fk_want_lines_entry_id_entries"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["platform_id"], ["platforms.id"], name=op.f("fk_want_lines_platform_id_platforms")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_want_lines")),
        sa.UniqueConstraint(
            "entry_id",
            "platform_id",
            "format",
            name=op.f("uq_want_lines_entry_id_platform_id_format"),
        ),
    )
    op.create_index(op.f("ix_want_lines_entry_id"), "want_lines", ["entry_id"], unique=False)
    op.create_index(op.f("ix_want_lines_platform_id"), "want_lines", ["platform_id"], unique=False)

    now = _now()
    rows = [
        {
            "id": uuid.uuid4(),
            "entry_id": entry_id,
            "platform_id": any_id,
            "format": fmt,
            "created_at": now,
            "updated_at": now,
        }
        for entry_id, want in connection.execute(sa.select(entries.c.id, entries.c.want))
        for fmt in LINES_OF_WANT.get(want, ())
    ]
    if rows:
        op.bulk_insert(want_lines, rows)
    log.info(
        "0015: %d WANT values became %d want lines on %s",
        len({r["entry_id"] for r in rows}),
        len(rows),
        ANY_PLATFORM,
    )
    op.execute("ALTER TABLE entries DROP COLUMN want")


def downgrade() -> None:
    connection = op.get_bind()
    op.add_column(
        "entries",
        sa.Column(
            "want",
            sa.Enum("physical", "digital", "either", "no", name="want", native_enum=False),
            server_default=sa.text("'no'"),
            nullable=False,
        ),
    )
    formats: dict[uuid.UUID, set[str]] = {}
    for entry_id, fmt in connection.execute(sa.select(want_lines.c.entry_id, want_lines.c.format)):
        formats.setdefault(entry_id, set()).add(fmt)
    for entry_id, found in formats.items():
        want = "either" if len(found) > 1 else next(iter(found))
        connection.execute(entries.update().where(entries.c.id == entry_id).values(want=want))
    op.drop_index(op.f("ix_want_lines_platform_id"), table_name="want_lines")
    op.drop_index(op.f("ix_want_lines_entry_id"), table_name="want_lines")
    op.drop_table("want_lines")

    used = sa.union(
        sa.select(sa.column("platform_id")).select_from(sa.table("copies")),
        sa.select(sa.column("platform_id"))
        .select_from(sa.table("sessions"))
        .where(sa.column("platform_id").is_not(None)),
    )
    seeded = [ANY_PLATFORM, *(name for name, _ in STORES)]
    connection.execute(
        platforms.delete().where(platforms.c.name.in_(seeded), platforms.c.id.not_in(used))
    )
    for column in ("hardware_state", "drm_free", "kind"):
        op.execute(f"ALTER TABLE platforms DROP COLUMN {column}")
