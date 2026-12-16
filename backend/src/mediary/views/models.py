"""Saved VIEWS and SORT POLICIES (README §5-6). Configs are stored as JSON."""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import Any

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mediary.db import Record
from mediary.library.enums import Medium


class ViewLayout(StrEnum):
    TABLE = "table"
    GRID = "grid"


class SortPolicy(Record):
    """A named SORT POLICY. `config` is a `mediary.sorting.policy.SortPolicyConfig` as JSON."""

    __tablename__ = "sort_policies"

    name: Mapped[str] = mapped_column(unique=True)
    config: Mapped[dict[str, Any]]


class SortPolicyDefault(Record):
    """The default SORT POLICY of a scope: "all" (the mixed view) or a MEDIUM value."""

    __tablename__ = "sort_policy_defaults"

    scope: Mapped[str] = mapped_column(unique=True)
    # RESTRICT: a policy that is a default must be replaced as one before it can be deleted.
    policy_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sort_policies.id", ondelete="RESTRICT"), index=True
    )

    policy: Mapped[SortPolicy] = relationship()


class View(Record):
    """A saved table configuration. No policy = the default of its scope."""

    __tablename__ = "views"

    name: Mapped[str] = mapped_column(unique=True)
    medium: Mapped[Medium | None]
    layout: Mapped[ViewLayout] = mapped_column(default=ViewLayout.TABLE)
    columns: Mapped[list[str]] = mapped_column(default=list)
    filters: Mapped[dict[str, Any]] = mapped_column(default=dict)
    policy_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sort_policies.id", ondelete="SET NULL"), index=True
    )

    policy: Mapped[SortPolicy | None] = relationship()
