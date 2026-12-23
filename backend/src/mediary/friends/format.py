"""The FRIENDS FILE format (stage 40, README §9): one strict model, used by the export and,
from stage 41, by the import (hostile input: unknown fields refused, sizes capped).

Version 1. The JSON schema snapshot is `friends/schema/friends_file_v1.schema.json`
(`uv run python -m mediary.friends.format` rewrites it; a test compares it).

The model is the **allow-list** of VISIBILITY (ADR-0013): it has no field for a note, a TAG,
a CUSTOM FIELD, a PIN, a SIDE DATASET, a TIER LIST, the SHOPPING LIST, a cover or a URL, so
the export cannot carry one. Ratings are half stars 1-10 as stored (0.5-5 stars).
"""

import json
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from mediary.library.enums import CopyFormat, DatePrecision, Medium, Status

FORMAT: Literal["mediary-friends"] = "mediary-friends"
FORMAT_VERSION: Literal[1] = 1
SCHEMA_PATH = Path(__file__).parent / "schema" / f"friends_file_v{FORMAT_VERSION}.schema.json"

# Caps for hostile input (stage 41); generous for a real library.
MAX_ROWS = 50_000
MAX_TEXT = 500
MAX_ID = 64

Text = Annotated[str, Field(max_length=MAX_TEXT)]
Rating = Annotated[int, Field(ge=1, le=10)]
TombstoneKind = Literal["entry", "session", "copy", "want_line", "all_time", "period_favourite"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FriendWork(Strict):
    id: uuid.UUID
    medium: Medium
    original_title: Text
    polish_title: Text | None = None
    release_date: date | None = None
    release_precision: DatePrecision = DatePrecision.UNKNOWN
    length: float | None = Field(default=None, ge=0, le=10_000_000)
    external_ids: dict[
        Annotated[str, Field(max_length=MAX_ID)], Annotated[str, Field(max_length=MAX_ID)]
    ] = Field(default={}, max_length=30)
    updated_at: datetime


class FriendEntry(Strict):
    id: uuid.UUID
    work_id: uuid.UUID
    priority: int | None = Field(default=None, ge=1, le=10)
    updated_at: datetime


class FriendSession(Strict):
    id: uuid.UUID
    entry_id: uuid.UUID
    sequence: int = Field(ge=0, le=10_000)
    status: Status
    start_date: date | None = None
    start_precision: DatePrecision = DatePrecision.UNKNOWN
    finish_date: date | None = None
    finish_precision: DatePrecision = DatePrecision.UNKNOWN
    period: Text | None = None  # the PERIOD's name
    quality: Rating | None = None
    enjoyment: Rating | None = None
    unsplit: bool = False
    updated_at: datetime


class FriendOwned(Strict):
    """A COPY or a want line: the PLATFORM by name and its format (never a PLATFORM id)."""

    id: uuid.UUID
    entry_id: uuid.UUID
    platform: Text
    format: CopyFormat | None = None
    updated_at: datetime


class FriendAllTime(Strict):
    id: uuid.UUID
    entry_id: uuid.UUID
    medium: Medium
    position: int = Field(ge=0, le=10_000)
    updated_at: datetime


class FriendFavourite(Strict):
    id: uuid.UUID
    session_id: uuid.UUID
    period: Text
    medium: Medium
    position: int = Field(ge=0, le=10_000)
    updated_at: datetime


class FriendPeriod(Strict):
    name: Text
    start_date: date | None = None
    end_date: date | None = None


class FriendTombstone(Strict):
    kind: TombstoneKind
    id: uuid.UUID
    deleted_at: datetime


class FriendsFile(Strict):
    format: Literal["mediary-friends"] = FORMAT
    format_version: Literal[1] = FORMAT_VERSION
    install_id: uuid.UUID
    exported_at: datetime
    periods: list[FriendPeriod] = Field(default=[], max_length=MAX_ROWS)
    works: list[FriendWork] = Field(default=[], max_length=MAX_ROWS)
    entries: list[FriendEntry] = Field(default=[], max_length=MAX_ROWS)
    sessions: list[FriendSession] = Field(default=[], max_length=MAX_ROWS)
    copies: list[FriendOwned] = Field(default=[], max_length=MAX_ROWS)
    want_lines: list[FriendOwned] = Field(default=[], max_length=MAX_ROWS)
    all_time: list[FriendAllTime] = Field(default=[], max_length=MAX_ROWS)
    period_favourites: list[FriendFavourite] = Field(default=[], max_length=MAX_ROWS)
    tombstones: list[FriendTombstone] = Field(default=[], max_length=MAX_ROWS * 4)


def schema_text() -> str:
    return json.dumps(FriendsFile.model_json_schema(), indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":  # pragma: no cover - writes the committed snapshot
    SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_PATH.write_text(schema_text(), encoding="utf-8")
    print(SCHEMA_PATH)
