"""prune empty yearly periods (data only)

Deletes automatic yearly PERIODS that no SESSION and no period favourite uses (manual testing
S17.8, round 2, 20/12/2026: a finish date typed as 1900 left a "1900" period that YEAR IN
REVIEW kept offering). From now on `mediary.library.service.prune_empty_yearly_periods` removes
them as sessions change; this cleans up the ones already in the database. Custom PERIODS (e.g.
Childhood) are never touched. Downgrade does nothing: the deleted periods were empty.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-20 16:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "DELETE FROM periods WHERE kind = 'yearly'"
        " AND id NOT IN (SELECT period_id FROM sessions WHERE period_id IS NOT NULL)"
        " AND id NOT IN (SELECT period_id FROM hof_period_favourites)"
    )


def downgrade() -> None:
    pass
