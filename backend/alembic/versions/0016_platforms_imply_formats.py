"""every platform implies its format; "Either" want lines

Owner's request, 23/12/2026: there is no physical / digital switch any more. Every PLATFORM,
format and store implies one (a 3DS copy is a physical cartridge, a Steam one digital), and
COPIES and want lines take it from their PLATFORM. Want lines offer the same PLATFORMS as
COPIES plus "No" (no line) and "Either" (the "Any platform" PLATFORM, now kind `any`, which
implies no format and only want lines may use).

Up:
- "Any platform" becomes kind `any` with no format;
- a platform / format without a format gets one: the seeded game platforms by the table below
  (consoles and PC physical, PC - Emulator digital), any other by its COPIES' usual format,
  else physical;
- COPIES and want lines take their PLATFORM's format (lines on "Any platform": none); want
  lines that end up the same twice for an ENTRY + PLATFORM are folded into one;
- `want_lines.format` becomes nullable and the unique key is ENTRY + PLATFORM.

Down makes `want_lines.format` required again (an "Either" line becomes a physical and a
digital line, as in 0015), turns "Any platform" back into a plain platform and clears the
formats this migration gave the seeded game platforms. Copy formats are not restored.

Only `want_lines` is rebuilt (batch): no table points at it.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-23 20:00:00
"""

import logging
import uuid
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger("alembic.runtime.migration")

ANY_PLATFORM = "Any platform"
# The seeded game platforms' formats; the same as mediary/library/defaults/platforms.toml.
GAME_FORMATS: dict[str, str] = {
    "PC": "physical",
    "PC - Emulator": "digital",
    "Switch 2": "physical",
    "3DS": "physical",
    "PS2": "physical",
    "Wii": "physical",
    "Xbox 360": "physical",
    "PSP": "physical",
}

platforms = sa.table(
    "platforms",
    sa.column("id", sa.Uuid),
    sa.column("name", sa.String),
    sa.column("format", sa.String),
    sa.column("kind", sa.String),
)
copies = sa.table(
    "copies", sa.column("id", sa.Uuid), sa.column("platform_id", sa.Uuid), sa.column("format")
)
want_lines = sa.table(
    "want_lines",
    sa.column("id", sa.Uuid),
    sa.column("entry_id", sa.Uuid),
    sa.column("platform_id", sa.Uuid),
    sa.column("format", sa.String),
    sa.column("created_at", sa.DateTime),
    sa.column("updated_at", sa.DateTime),
)

OLD_UNIQUE = "uq_want_lines_entry_id_platform_id_format"
NEW_UNIQUE = "uq_want_lines_entry_id_platform_id"


def _implied(connection: sa.Connection, platform_id: uuid.UUID, name: str) -> str:
    if name in GAME_FORMATS:
        return GAME_FORMATS[name]
    used = Counter(
        connection.execute(
            sa.select(copies.c.format).where(copies.c.platform_id == platform_id)
        ).scalars()
    ).most_common(1)
    return str(used[0][0]) if used else "physical"


def upgrade() -> None:
    connection = op.get_bind()
    connection.execute(
        platforms.update().where(platforms.c.name == ANY_PLATFORM).values(kind="any", format=None)
    )
    missing = connection.execute(
        sa.select(platforms.c.id, platforms.c.name).where(
            platforms.c.format.is_(None), platforms.c.kind.in_(("platform", "format", "store"))
        )
    ).all()
    for platform_id, name in missing:
        fmt = "digital" if name in ("Steam", "GOG", "Epic Games Store") else None
        fmt = fmt or _implied(connection, platform_id, name)
        connection.execute(
            platforms.update().where(platforms.c.id == platform_id).values(format=fmt)
        )
        log.info("0016: %s now implies %s", name, fmt)

    formats: dict[uuid.UUID, str | None] = dict(
        connection.execute(sa.select(platforms.c.id, platforms.c.format)).all()
    )
    changed = 0
    for copy_id, platform_id, fmt in connection.execute(
        sa.select(copies.c.id, copies.c.platform_id, copies.c.format)
    ).all():
        implied = formats.get(platform_id)
        if implied is not None and implied != fmt:
            connection.execute(copies.update().where(copies.c.id == copy_id).values(format=implied))
            changed += 1
    stranded = sum(
        1
        for platform_id in connection.execute(sa.select(copies.c.platform_id)).scalars()
        if formats.get(platform_id) is None
    )
    log.info("0016: %d copies took their platform's format", changed)
    if stranded:
        log.warning("0016: %d copies sit on a platform with no format; move them", stranded)

    seen: set[tuple[uuid.UUID, uuid.UUID]] = set()
    folded = 0
    for line_id, entry_id, platform_id in connection.execute(
        sa.select(want_lines.c.id, want_lines.c.entry_id, want_lines.c.platform_id).order_by(
            want_lines.c.created_at
        )
    ).all():
        if (entry_id, platform_id) in seen:
            connection.execute(want_lines.delete().where(want_lines.c.id == line_id))
            folded += 1
        else:
            seen.add((entry_id, platform_id))
    with op.batch_alter_table("want_lines") as batch:
        batch.drop_constraint(OLD_UNIQUE, type_="unique")
        batch.alter_column(
            "format",
            existing_type=sa.Enum("physical", "digital", name="copyformat", native_enum=False),
            nullable=True,
        )
        batch.create_unique_constraint(NEW_UNIQUE, ["entry_id", "platform_id"])
    for platform_id, fmt in formats.items():
        connection.execute(
            want_lines.update().where(want_lines.c.platform_id == platform_id).values(format=fmt)
        )
    log.info("0016: %d want lines folded into one per entry and platform", folded)


def downgrade() -> None:
    connection = op.get_bind()
    with op.batch_alter_table("want_lines") as batch:
        batch.drop_constraint(NEW_UNIQUE, type_="unique")
        batch.create_unique_constraint(OLD_UNIQUE, ["entry_id", "platform_id", "format"])
    now = datetime.now(UTC).replace(tzinfo=None)
    either = connection.execute(
        sa.select(want_lines.c.id, want_lines.c.entry_id, want_lines.c.platform_id).where(
            want_lines.c.format.is_(None)
        )
    ).all()
    for line_id, entry_id, platform_id in either:
        connection.execute(
            want_lines.update().where(want_lines.c.id == line_id).values(format="physical")
        )
        connection.execute(
            want_lines.insert().values(
                id=uuid.uuid4(),
                entry_id=entry_id,
                platform_id=platform_id,
                format="digital",
                created_at=now,
                updated_at=now,
            )
        )
    with op.batch_alter_table("want_lines") as batch:
        batch.alter_column(
            "format",
            existing_type=sa.Enum("physical", "digital", name="copyformat", native_enum=False),
            nullable=False,
        )
    connection.execute(platforms.update().where(platforms.c.kind == "any").values(kind="platform"))
    connection.execute(
        platforms.update()
        .where(platforms.c.name.in_(list(GAME_FORMATS)), platforms.c.kind == "platform")
        .values(format=None)
    )
