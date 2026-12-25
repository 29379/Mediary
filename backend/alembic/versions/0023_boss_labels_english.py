"""boss DICTIONARY labels in English

Stage 45 (ADR-0020): the boss sheet's Polish DICTIONARY labels become English in every SIDE
DATASET that has them: groups `Główni` → `Main`, `Opcjonalni` → `Optional`, source
`Podstawka` → `Base game`. A database without them is left as it is. Down renames them back.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-25 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

dictionary = sa.table(
    "side_dictionary", sa.column("group", sa.String), sa.column("source", sa.String)
)

GROUPS = {"Główni": "Main", "Opcjonalni": "Optional"}
SOURCES = {"Podstawka": "Base game"}


def _rename(column: str, names: dict[str, str]) -> None:
    connection = op.get_bind()
    for old, new in names.items():
        connection.execute(
            dictionary.update().where(dictionary.c[column] == old).values({column: new})
        )


def upgrade() -> None:
    _rename("group", GROUPS)
    _rename("source", SOURCES)


def downgrade() -> None:
    _rename("group", {new: old for old, new in GROUPS.items()})
    _rename("source", {new: old for old, new in SOURCES.items()})
