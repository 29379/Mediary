"""library order sort policy (data only)

Adds the "Library order" SORT POLICY (manual testing S9.1, 19/12/2026): In progress first and no
🏆 / ❤️ groups (those live on the dashboards). It copies the weights and sort keys of
"Spreadsheet order" when that exists, and becomes the default of every scope whose default is
still "Spreadsheet order". Scopes with another default keep it. "Spreadsheet order" itself is
left unchanged. Seeding (`mediary seed`) adds the same policy to a fresh database; its groups
come from `mediary/sorting/defaults/policies.toml`, and a test keeps the two equal.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-19 22:00:00
"""

import json
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = "Library order"
OLD_NAME = "Spreadsheet order"


def _group(key: str, label: str, status: str, unreleased: bool | None = None) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "hof_tier": None,
        "status": [status],
        "unreleased": unreleased,
        "pinned": None,
    }


GROUPS: list[dict[str, Any]] = [
    _group("in_progress", "In progress", "in_progress"),
    _group("paused", "Paused", "paused"),
    _group("backlog", "Backlog", "backlog", unreleased=False),
    _group("unreleased", "Unreleased", "backlog", unreleased=True),
    _group("finished", "Finished", "finished"),
    _group("dropped", "Dropped", "dropped"),
]
DEFAULT_SORT: list[dict[str, Any]] = [{"key": "score", "descending": False}]
DEFAULT_WEIGHTS: dict[str, float] = {"length": 0.05, "priority": 1.5, "owned": 0.0}

policies = sa.table(
    "sort_policies",
    sa.column("id", sa.CHAR(32)),
    sa.column("name", sa.String),
    sa.column("config", sa.JSON),
    sa.column("created_at", sa.DateTime),
    sa.column("updated_at", sa.DateTime),
)
defaults = sa.table(
    "sort_policy_defaults",
    sa.column("policy_id", sa.CHAR(32)),
    sa.column("updated_at", sa.DateTime),
)


def _policy_id(connection: sa.Connection, name: str) -> str | None:
    return connection.execute(
        sa.select(policies.c.id).where(policies.c.name == name)
    ).scalar_one_or_none()


def upgrade() -> None:
    connection = op.get_bind()
    if _policy_id(connection, NAME) is not None:
        return
    old = connection.execute(
        sa.select(policies.c.id, policies.c.config).where(policies.c.name == OLD_NAME)
    ).first()
    old_config: dict[str, Any] = {}
    if old is not None:
        raw = old.config
        old_config = json.loads(raw) if isinstance(raw, str) else dict(raw)
    config = {
        "groups": GROUPS,
        "sort": old_config.get("sort", DEFAULT_SORT),
        "weights": old_config.get("weights", DEFAULT_WEIGHTS),
    }
    now = datetime.now(UTC).replace(tzinfo=None)
    new_id = uuid.uuid4().hex
    op.bulk_insert(
        policies,
        [{"id": new_id, "name": NAME, "config": config, "created_at": now, "updated_at": now}],
    )
    if old is not None:
        connection.execute(
            defaults.update()
            .where(defaults.c.policy_id == old.id)
            .values(policy_id=new_id, updated_at=now)
        )


def downgrade() -> None:
    connection = op.get_bind()
    new_id = _policy_id(connection, NAME)
    if new_id is None:
        return
    old_id = _policy_id(connection, OLD_NAME)
    now = datetime.now(UTC).replace(tzinfo=None)
    if old_id is not None:
        connection.execute(
            defaults.update()
            .where(defaults.c.policy_id == new_id)
            .values(policy_id=old_id, updated_at=now)
        )
    else:
        connection.execute(defaults.delete().where(defaults.c.policy_id == new_id))
    connection.execute(sa.delete(policies).where(policies.c.id == new_id))
