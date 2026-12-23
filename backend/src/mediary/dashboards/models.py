"""Named DASHBOARDS (stage 39, README §6): an ordered list of widget configs as JSON."""

from typing import Any

from sqlalchemy import JSON
from sqlalchemy.orm import Mapped, mapped_column

from mediary.db import Record


class Dashboard(Record):
    """A named dashboard. `widgets` is a list of `mediary.dashboards.saved.WidgetConfig` as
    JSON, in display order; `position` orders the dashboards in the picker."""

    __tablename__ = "dashboards"

    name: Mapped[str] = mapped_column(unique=True)
    position: Mapped[int] = mapped_column(default=0)
    widgets: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
