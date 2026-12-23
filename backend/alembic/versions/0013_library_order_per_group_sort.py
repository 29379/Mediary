"""library order: per-medium score, per-group sort, rating slider (data only)

Manual testing round 4 (S30 notes, 23/12/2026): the PRIORITY SCORE (the BASE score) sorts only
In progress / Paused / Backlog, and differs per MEDIUM; Unreleased sorts by PRIORITY; Finished
and Dropped sort 🏆 first, then ❤️, then by rating (quality * quality_share + enjoyment * (1 -
quality_share)). This adds to the stored "Library order":

- `sort` on the unreleased / finished / dropped groups, when the group exists and has none;
- `medium_weights` (films, books, albums: priority only), when it has none;
- `quality_share` = 0.5, when it has none.

The policy's own `weights` and anything the user changed are left alone. Other policies are not
touched (the new keys are optional). Seeding adds the same config to a fresh database; its
values come from `mediary/sorting/defaults/policies.toml`, and a test keeps the two equal.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-23 14:00:00
"""

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = "Library order"
_BY_RATING: list[dict[str, Any]] = [
    {"key": "hof", "descending": False},
    {"key": "rating", "descending": True},
]
GROUP_SORT: dict[str, list[dict[str, Any]]] = {
    "unreleased": [{"key": "priority", "descending": False}],
    "finished": _BY_RATING,
    "dropped": _BY_RATING,
}
_PRIORITY_ONLY: dict[str, float] = {"length": 0.0, "priority": 1.5, "owned": 0.0}
MEDIUM_WEIGHTS: dict[str, dict[str, float]] = {
    "film": _PRIORITY_ONLY,
    "book": _PRIORITY_ONLY,
    "album": _PRIORITY_ONLY,
}
QUALITY_SHARE = 0.5

policies = sa.table(
    "sort_policies",
    sa.column("id", sa.CHAR(32)),
    sa.column("name", sa.String),
    sa.column("config", sa.JSON),
    sa.column("updated_at", sa.DateTime),
)


def _load(raw: object) -> dict[str, Any]:
    return json.loads(raw) if isinstance(raw, str) else dict(raw)  # type: ignore[call-overload]


def _rewrite(change: Any) -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.select(policies.c.id, policies.c.config).where(policies.c.name == NAME)
    ).all()
    now = datetime.now(UTC).replace(tzinfo=None)
    for row in rows:
        config = change(_load(row.config))
        connection.execute(
            policies.update().where(policies.c.id == row.id).values(config=config, updated_at=now)
        )


def _add(config: dict[str, Any]) -> dict[str, Any]:
    groups = [
        {**group, "sort": GROUP_SORT[group["key"]]}
        if group.get("key") in GROUP_SORT and not group.get("sort")
        else {**group, "sort": group.get("sort")}
        for group in config.get("groups", [])
    ]
    return {
        **config,
        "groups": groups,
        "medium_weights": config.get("medium_weights") or MEDIUM_WEIGHTS,
        "quality_share": config.get("quality_share", QUALITY_SHARE),
    }


def _remove(config: dict[str, Any]) -> dict[str, Any]:
    groups = [
        {key: value for key, value in group.items() if key != "sort"}
        for group in config.get("groups", [])
    ]
    rest = {
        key: value
        for key, value in config.items()
        if key not in ("medium_weights", "quality_share")
    }
    return {**rest, "groups": groups}


def upgrade() -> None:
    _rewrite(_add)


def downgrade() -> None:
    _rewrite(_remove)
