"""Spreadsheet covers: the picture anchored in each period-sheet row becomes that row's COVER.

Sheet → drawing → image comes from the workbook relationships (reader.images); the anchor's
top-left row is matched to the imported row on that sheet, and the row's IMPORT LINK gives the
ENTRY. Images are stored as already cropped (source `spreadsheet`, method `manual`). Sheets are
read oldest first, so a merged ENTRY ends with its newest sheet's picture as current. A re-run
adds only images the entry doesn't have yet and never overrides a cover chosen from elsewhere.
"""

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from mediary.covers.models import Cover
from mediary.covers.service import add_prepared_image
from mediary.covers.storage import CoverStore, CoverStoreError
from mediary.imports.report import ImportReport
from mediary.imports.spreadsheet.mapper import GameRow, SpreadsheetSpec
from mediary.imports.spreadsheet.reader import open_workbook
from mediary.library import protection
from mediary.library.models import Entry, EntrySession

SOURCE = "spreadsheet"


def import_covers(
    db: Session,
    path: Path,
    spec: SpreadsheetSpec,
    rows: Iterable[GameRow],
    links: Mapping[str, EntrySession],
    report: ImportReport,
    store: CoverStore | None,
    *,
    new_entries: Collection[Entry] = (),
) -> None:
    """Link every anchored picture to its row's ENTRY. With no store (a dry run) the mapping is
    only counted; nothing is written. `new_entries` (created by this run) only follow their own
    protection switch, not the MEDIUM's default (ADR-0027)."""
    row_keys = {(row.sheet, row.row): row.source_key for row in rows}
    defaults = protection.load_defaults(db)
    covers: dict[object, list[Cover]] = defaultdict(list)
    if store is not None:
        for cover in db.scalars(select(Cover).order_by(Cover.fetched_at, Cover.created_at)):
            covers[cover.entry_id].append(cover)
    with open_workbook(path) as workbook:
        for sheet in spec.sheets:
            if sheet.name not in workbook.sheet_names:
                continue
            linked = 0
            for image in workbook.images(sheet.name):
                key = row_keys.get((sheet.name, image.row))
                session = links.get(key) if key is not None else None
                if session is None:
                    report.count("covers unmapped")
                    report.warn(f"cover in {sheet.name!r} row {image.row} has no imported row")
                    continue
                linked += 1
                entry = session.entry
                fresh = entry in new_entries
                if protection.is_protected(entry, defaults, new=fresh):  # PROTECTED (stage 48)
                    report.count(f"covers {protection.SKIPPED}")
                    continue
                if store is None:
                    continue
                try:
                    added = add_prepared_image(
                        db,
                        store,
                        entry,
                        covers[entry.id],
                        workbook.read_part(image.part),
                        source=SOURCE,
                    )
                except CoverStoreError as error:
                    report.warn(f"cover in {sheet.name!r} row {image.row}: {error}")
                    continue
                report.count("covers added" if added else "covers unchanged")
            report.counts[f"covers {sheet.name}"] = linked
