"""Closed value sets of the library. Their per-value settings live in defaults/*.toml."""

from enum import StrEnum


class Medium(StrEnum):
    GAME = "game"
    BOOK = "book"
    FILM = "film"
    TV = "tv"
    ALBUM = "album"


class Status(StrEnum):
    BACKLOG = "backlog"
    IN_PROGRESS = "in_progress"
    PAUSED = "paused"
    FINISHED = "finished"
    DROPPED = "dropped"


class DatePrecision(StrEnum):
    """How much of a stored date is known. `year` dates are stored as 1 Jan, `month` as day 1."""

    DAY = "day"
    MONTH = "month"
    YEAR = "year"
    UNKNOWN = "unknown"


class PeriodKind(StrEnum):
    YEARLY = "yearly"  # one per calendar year, created automatically
    CUSTOM = "custom"  # named by the user or an importer, dates optional


class CopyFormat(StrEnum):
    PHYSICAL = "physical"
    DIGITAL = "digital"


class PlatformKind(StrEnum):
    """What a PLATFORM is (stage 31): a device or system to play / watch / read on, a format
    (Blu-ray, paperback, vinyl), a hardware item (owned or wanted), or a store (Steam, GOG).
    Platforms, formats and stores each imply physical or digital (23/12/2026).

    ANY is the want-only "Either" option ("Any platform"): it implies no format, and no COPY
    or SESSION may use it."""

    PLATFORM = "platform"
    FORMAT = "format"
    HARDWARE = "hardware"
    STORE = "store"
    ANY = "any"


class HardwareState(StrEnum):
    """Whether a hardware PLATFORM is owned or wanted (only hardware has one)."""

    OWNED = "owned"
    WANTED = "wanted"


class CustomFieldType(StrEnum):
    TEXT = "text"
    NUMBER = "number"
    BOOLEAN = "boolean"
    CHOICE = "choice"
    DATE = "date"


class Visibility(StrEnum):
    """Who may see a field or dataset (README §9): never leaves the PC, or goes into the
    FRIENDS FILE."""

    PRIVATE = "private"
    FRIENDS = "friends"
