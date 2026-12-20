"""The SIDE DATASET IMPORTER (README §10): seeds the boss dataset once, then the app is master.

First import: the dataset, its DICTIONARY, PARAMETERS, SUBJECTS and ITEMS (file order → PLAY
ORDER, 0-rated rows kept). Re-import: items are matched on (subject, item name); new subjects,
categories and items are appended (never reordering existing ones) and differences in category,
rating or image come back as `changes` (never for an image uploaded in the app), applied only
when the user confirms them (`mediary.side_datasets.service.apply_changes`).
"""

import uuid
from pathlib import Path

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, sessionmaker

from mediary.imports.report import ImportReport
from mediary.imports.side_dataset.parser import (
    ParsedDataset,
    ParsedItem,
    SideDatasetSpec,
    load_spec,
    parse_file,
)
from mediary.side_datasets import service
from mediary.side_datasets.images import uploaded_name
from mediary.side_datasets.models import SideDataset, SideItem, SideSubject
from mediary.side_datasets.service import DictionaryRow, ItemChange

IMPORTER = "side_dataset"


class SideDatasetImport(BaseModel):
    """The job result: the report, the dataset and the changes waiting for confirmation."""

    report: ImportReport
    dataset_id: uuid.UUID | None = None  # None after a dry run of the first import
    first_import: bool
    changes: list[ItemChange] = Field(default_factory=list)


def _count_items(report: ImportReport, parsed: ParsedDataset) -> None:
    for item in parsed.items:
        report.count(f"items {item.subject}")


def _new_dataset(
    db: Session, parsed: ParsedDataset, spec: SideDatasetSpec, report: ImportReport
) -> SideDataset:
    low, high = spec.rating_scale
    dataset = service.create_dataset(
        db,
        spec.dataset_name,
        rating_min=low,
        rating_max=high,
        zero_unrated=spec.zero_unrated,
        parameters=parsed.parameters,
    )
    service.set_dictionary(
        db, dataset, [DictionaryRow(c.category, c.group, c.source) for c in parsed.dictionary]
    )
    for subject in parsed.subjects:
        service.add_subject(db, dataset, subject.label, subject.short_label)
    _add_items(db, dataset, parsed.items, report)
    return dataset


def _add_items(
    db: Session, dataset: SideDataset, items: list[ParsedItem], report: ImportReport
) -> None:
    subjects = {subject.label: subject for subject in dataset.subjects}
    for item in items:
        service.add_item(
            db,
            subjects[item.subject],
            item.name,
            item.category,
            item.rating,
            image_path=item.image_path,
        )
        report.created += 1


def _changes(subject: SideSubject, existing: SideItem, item: ParsedItem) -> list[ItemChange]:
    differences: list[tuple[str, str | int | None, str | int | None]] = [
        ("category", existing.category, item.category),
        ("rating", existing.rating, item.rating),
    ]
    # An empty image cell never clears the app's image, and an uploaded image always wins.
    if item.image_path is not None and uploaded_name(existing.image_path) is None:
        differences.append(("image_path", existing.image_path, item.image_path))
    return [
        ItemChange.model_validate(
            {
                "item_id": existing.id,
                "subject": subject.label,
                "item": existing.name,
                "field": field,
                "old": old,
                "new": new,
            }
        )
        for field, old, new in differences
        if old != new
    ]


def _update_dataset(
    db: Session, dataset: SideDataset, parsed: ParsedDataset, report: ImportReport
) -> list[ItemChange]:
    known_categories = {entry.category for entry in dataset.dictionary}
    for category in parsed.dictionary:
        if category.category not in known_categories:
            service.add_dictionary_entry(
                db, dataset, DictionaryRow(category.category, category.group, category.source)
            )
            report.count("categories added")
    subjects = {subject.label: subject for subject in dataset.subjects}
    for parsed_subject in parsed.subjects:
        if parsed_subject.label not in subjects:
            subjects[parsed_subject.label] = service.add_subject(
                db, dataset, parsed_subject.label, parsed_subject.short_label
            )
            report.count("subjects added")
    existing = {
        (subject.label, item.name): (subject, item)
        for subject in dataset.subjects
        for item in subject.items
    }
    new_items: list[ParsedItem] = []
    changes: list[ItemChange] = []
    for item in parsed.items:
        found = existing.pop((item.subject, item.name), None)
        if found is None:
            new_items.append(item)
            continue
        item_changes = _changes(*found, item)
        changes.extend(item_changes)
        if not item_changes:
            report.skipped += 1
    _add_items(db, dataset, new_items, report)
    report.updated = len({change.item_id for change in changes})
    if existing:
        report.count("items only in the app", len(existing))
    return changes


def import_side_dataset(db: Session, path: Path, *, dry_run: bool) -> SideDatasetImport:
    """Read `path` (.xlsx or .csv) and import it into the session (the caller commits)."""
    spec = load_spec()
    parsed = parse_file(path)
    report = ImportReport(importer=IMPORTER, dry_run=dry_run)
    report.read = len(parsed.items) + parsed.skipped
    report.skipped = parsed.skipped
    report.warnings.extend(parsed.warnings)
    _count_items(report, parsed)
    dataset = service.find_dataset(db, spec.dataset_name)
    if dataset is None:
        dataset = _new_dataset(db, parsed, spec, report)
        return SideDatasetImport(
            report=report, dataset_id=None if dry_run else dataset.id, first_import=True
        )
    changes = _update_dataset(db, dataset, parsed, report)
    return SideDatasetImport(
        report=report, dataset_id=dataset.id, first_import=False, changes=changes
    )


def run_import(sessions: sessionmaker[Session], path: Path, *, dry_run: bool) -> SideDatasetImport:
    """Run the import in one transaction: committed, or rolled back for a dry run."""
    with sessions() as db:
        result = import_side_dataset(db, path, dry_run=dry_run)
        if dry_run:
            db.rollback()
        else:
            db.commit()
    return result
