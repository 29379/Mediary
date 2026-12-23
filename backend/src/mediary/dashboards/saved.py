"""Named DASHBOARDS (stage 39): widget configs and CRUD over the `dashboards` table.

A dashboard is an ordered list of widgets, each with its own MEDIUM, optional PLATFORM, title
and width. The period / release picker belongs to the dashboard (the page), not the widget, so
it is not stored. Widgets reuse the preset widget queries (`GET /api/dashboards/widgets/{kind}`).
"""

import uuid
from collections.abc import Sequence
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from mediary.dashboards.models import Dashboard
from mediary.library.enums import Medium, PlatformKind
from mediary.library.models import Platform

MAX_WIDGETS = 40
MAX_TITLE = 80


class WidgetKind(StrEnum):
    """The preset widget kinds; a saved widget is one of them (no new statistics, ADR-0013)."""

    COUNTS = "counts"
    DISTRIBUTIONS = "distributions"
    SCATTER = "scatter"
    HALL_OF_FAME = "hall-of-fame"
    TOP_BY_YEAR = "top-by-year"


PRESET_KINDS: tuple[WidgetKind, ...] = tuple(WidgetKind)


class WidgetConfig(BaseModel):
    """One saved widget. Unknown keys, kinds, MEDIUMS or widths are refused (422)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: WidgetKind
    medium: Medium
    platform_id: uuid.UUID | None = None
    title: str | None = Field(default=None, max_length=MAX_TITLE)
    width: Literal["half", "full"] = "half"


class DashboardNotFoundError(LookupError):
    pass


class DashboardNameTakenError(ValueError):
    pass


class WidgetPlatformError(ValueError):
    pass


def check_widget_platforms(db: Session, widgets: Sequence[WidgetConfig]) -> None:
    """Every PLATFORM a widget names must exist, be a usable platform (not hardware, not
    "Either") and belong to the widget's MEDIUM."""
    wanted = {w.platform_id for w in widgets if w.platform_id is not None}
    if not wanted:
        return
    found = {p.id: p for p in db.scalars(select(Platform).where(Platform.id.in_(wanted)))}
    for index, widget in enumerate(widgets):
        if widget.platform_id is None:
            continue
        platform = found.get(widget.platform_id)
        if platform is None:
            raise WidgetPlatformError(f"widget {index + 1}: platform not found")
        if platform.kind in (PlatformKind.HARDWARE, PlatformKind.ANY):
            raise WidgetPlatformError(f"widget {index + 1}: {platform.name} is not a platform")
        if not platform.fits(widget.medium):
            raise WidgetPlatformError(
                f"widget {index + 1}: {platform.name} is not a platform of {widget.medium.value}"
            )


def widgets_of(dashboard: Dashboard) -> list[WidgetConfig]:
    return [WidgetConfig.model_validate(w) for w in dashboard.widgets]


def list_dashboards(db: Session) -> list[Dashboard]:
    return list(db.scalars(select(Dashboard).order_by(Dashboard.position, Dashboard.name)))


def get_dashboard(db: Session, dashboard_id: uuid.UUID) -> Dashboard:
    dashboard = db.get(Dashboard, dashboard_id)
    if dashboard is None:
        raise DashboardNotFoundError("dashboard not found")
    return dashboard


def _check_name(db: Session, name: str, own_id: uuid.UUID | None) -> None:
    clash = db.scalar(select(Dashboard).where(Dashboard.name == name))
    if clash is not None and clash.id != own_id:
        raise DashboardNameTakenError(f"a dashboard named {name!r} already exists")


def _dump(widgets: Sequence[WidgetConfig]) -> list[dict[str, object]]:
    return [w.model_dump(mode="json") for w in widgets]


def create_dashboard(db: Session, name: str, widgets: Sequence[WidgetConfig]) -> Dashboard:
    name = name.strip()
    _check_name(db, name, None)
    check_widget_platforms(db, widgets)
    last = db.scalar(select(func.max(Dashboard.position)))
    dashboard = Dashboard(name=name, position=(last or 0) + 1, widgets=_dump(widgets))
    db.add(dashboard)
    db.flush()
    return dashboard


def update_dashboard(
    db: Session, dashboard: Dashboard, name: str, widgets: Sequence[WidgetConfig]
) -> Dashboard:
    name = name.strip()
    _check_name(db, name, dashboard.id)
    check_widget_platforms(db, widgets)
    dashboard.name = name
    dashboard.widgets = _dump(widgets)
    db.flush()
    return dashboard


def delete_dashboard(db: Session, dashboard: Dashboard) -> None:
    db.delete(dashboard)
    db.flush()
