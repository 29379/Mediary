"""The settings table: one JSON document per key."""

from typing import Any

from sqlalchemy.orm import Mapped, mapped_column

from mediary.db import Record


class AppSetting(Record):
    """A stored setting. `value` is validated by `mediary.preferences.service`."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(unique=True)
    value: Mapped[dict[str, Any]]
