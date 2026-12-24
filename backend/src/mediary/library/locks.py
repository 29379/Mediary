"""Locked WORK fields (README §11, stage 29): a field the user edited stays as edited.

The locks live in `Work.details["locks"]`, a map of locked field → its **fetched value**: the
value it had before the first edit, then whatever a writer last tried to put there. "Revert
to fetched" restores that value and removes the lock. No migration and no new table: nothing
filters on locks in a query.

Lockable fields: `original_title`, `polish_title`, `release_date` (with its precision),
`length`, `creators` (the names in the MEDIUM's `creator_detail`, media.toml: an album's
artists, a book's authors; beta round), and one per external-ID SOURCE (`ids:<source>`: a
removed or changed ID is never re-added by enrichment; its fetched value is not kept).

**Every WORK writer** (enrichment, the A5 refresh, QUICK-ADD completion, every importer, and
any later SOURCE or importer) changes these fields only through `write` and adds IDs only
where `may_add_id` allows. The user's edits go through `edit`, `lock_id` and `revert`.
"""

from collections.abc import Callable
from datetime import date
from typing import Any, Final

from mediary.library.enums import DatePrecision
from mediary.library.media import load_media_settings
from mediary.library.models import Work

LOCKS_KEY: Final = "locks"
CREATORS: Final = "creators"
FIELDS: Final = ("original_title", "polish_title", "release_date", "length", CREATORS)
ID_PREFIX: Final = "ids:"
KEPT: Final = "kept your edit"

type Kept = Callable[[str], None]
type Release = tuple[date | None, DatePrecision]


def id_field(source: str) -> str:
    return f"{ID_PREFIX}{source}"


def locks(work: Work) -> dict[str, Any]:
    """The WORK's locked fields → their fetched values (a copy)."""
    found = (work.details or {}).get(LOCKS_KEY)
    return dict(found) if isinstance(found, dict) else {}


def is_locked(work: Work, field: str) -> bool:
    return field in locks(work)


def public_details(details: dict[str, Any]) -> dict[str, Any]:
    """`details` without the lock bookkeeping (what the Details tab lists as metadata)."""
    return {key: value for key, value in details.items() if key != LOCKS_KEY}


def _set_locks(work: Work, found: dict[str, Any]) -> None:
    # A new dict, so SQLAlchemy sees the JSON column change.
    details = public_details(dict(work.details or {}))
    if found:
        details[LOCKS_KEY] = found
    work.details = details


def creator_key(work: Work) -> str:
    """The `details` key holding the WORK's makers (ValueError for a MEDIUM without one)."""
    key = load_media_settings()[work.medium].creator_detail
    if key is None:
        raise ValueError(f"a {work.medium.value} has no creator field")
    return key


def is_creator_locked(work: Work, key: str) -> bool:
    """Whether `key` of `details` is the creator detail the user edited (writers skip it)."""
    return is_locked(work, CREATORS) and key == creator_key(work)


def _current(work: Work, field: str) -> Any:
    if field == "release_date":
        return (work.release_date, work.release_precision)
    if field == CREATORS:
        value = (work.details or {}).get(creator_key(work))
        return [str(name) for name in value] if isinstance(value, list) else []
    return getattr(work, field)


def _assign(work: Work, field: str, value: Any) -> None:
    if field == "release_date":
        work.release_date, work.release_precision = value
    elif field == CREATORS:
        details = dict(work.details or {})  # a new dict, so SQLAlchemy sees the change
        if value:
            details[creator_key(work)] = list(value)
        else:
            details.pop(creator_key(work), None)
        work.details = details
    else:
        setattr(work, field, value)


def _encode(field: str, value: Any) -> Any:
    if field == "release_date":
        day, precision = value
        return {"date": day.isoformat() if day else None, "precision": precision.value}
    return value


def _decode(field: str, value: Any) -> Any:
    if field == "release_date":
        raw = value if isinstance(value, dict) else {}
        day = raw.get("date")
        return (
            date.fromisoformat(day) if day else None,
            DatePrecision(raw.get("precision", DatePrecision.UNKNOWN.value)),
        )
    return value


def _check(field: str) -> None:
    if field not in FIELDS and not field.startswith(ID_PREFIX):
        raise ValueError(f"{field!r} cannot be locked")


def write(work: Work, field: str, value: Any, kept: Kept | None = None) -> bool:
    """A writer sets `field` (a release date is `(date, precision)`). Returns whether the
    field changed. A locked field keeps the user's value: `value` becomes its fetched value,
    and `kept` (e.g. `ImportReport.count`) hears "kept your edit" when it differs."""
    _check(field)
    found = locks(work)
    if field in found:
        if value != _current(work, field):
            if kept is not None:
                kept(KEPT)
            encoded = _encode(field, value)
            if found[field] != encoded:
                found[field] = encoded
                _set_locks(work, found)
        return False
    if value == _current(work, field):
        return False
    _assign(work, field, value)
    return True


def edit(work: Work, field: str, value: Any) -> None:
    """The user sets `field`: it is locked, and the value it had becomes its fetched value
    (unless it was locked already, which keeps the fetched value it has)."""
    _check(field)
    found = locks(work)
    if field not in found:
        found[field] = _encode(field, _current(work, field))
        _set_locks(work, found)
    _assign(work, field, value)


def revert(work: Work, field: str) -> None:
    """ "Revert to fetched": the fetched value comes back and the lock goes. An ID lock only
    unlocks (the next Enrich / refresh may add that SOURCE's ID again)."""
    _check(field)
    found = locks(work)
    if field not in found:
        return
    fetched = found.pop(field)
    if not field.startswith(ID_PREFIX):
        _assign(work, field, _decode(field, fetched))
    _set_locks(work, found)


def lock_id(work: Work, source: str) -> None:
    """The user added, changed or removed `source`'s ID: writers leave that SOURCE alone."""
    found = locks(work)
    if id_field(source) not in found:
        found[id_field(source)] = None
        _set_locks(work, found)


def may_add_id(work: Work, source: str) -> bool:
    """Whether a writer may store an ID of `source` on the WORK (it has none, and the user
    has not locked that SOURCE)."""
    return not is_locked(work, id_field(source)) and all(
        external.source != source for external in work.external_ids
    )
