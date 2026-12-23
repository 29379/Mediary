"""The install UUID (stage 40): made once, names this Mediary in every FRIENDS FILE."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from mediary.preferences.models import AppSetting

INSTALL_KEY = "install"


def install_id(db: Session) -> uuid.UUID:
    """This install's UUID, created (and flushed) on first use; the caller commits."""
    row = db.scalar(select(AppSetting).where(AppSetting.key == INSTALL_KEY))
    if row is not None and isinstance(row.value.get("id"), str):
        return uuid.UUID(row.value["id"])
    new = uuid.uuid4()
    if row is None:
        db.add(AppSetting(key=INSTALL_KEY, value={"id": str(new)}))
    else:
        row.value = {"id": str(new)}
    db.flush()
    return new
