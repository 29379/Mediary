"""Database operations on SIDE DATASETS. Callers commit; functions only flush."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from mediary.library.enums import Visibility
from mediary.library.models import Entry
from mediary.side_datasets.images import ImageError, ItemImageStore, uploaded_name
from mediary.side_datasets.models import SideDataset, SideDictionaryEntry, SideItem, SideSubject
from mediary.side_datasets.parameters import DatasetParameters, load_defaults
from mediary.side_datasets.stats import StatsCategory, StatsInput, StatsItem, StatsSubject


class DuplicateNameError(ValueError):
    """A dataset, subject, item or dictionary category with that name exists."""


class InvalidValueError(ValueError):
    """A value the dataset can't take (a rating off the scale, a bad order, an unknown entry)."""


@dataclass(frozen=True)
class DatasetSummary:
    dataset: SideDataset
    subjects: int
    items: int


@dataclass(frozen=True)
class DictionaryRow:
    category: str
    group: str
    source: str


ChangeField = Literal["category", "rating", "image_path"]


class ItemChange(BaseModel):
    """One difference a re-import found between the file and the app (applied on confirm)."""

    item_id: uuid.UUID
    subject: str
    item: str
    field: ChangeField
    old: str | int | None
    new: str | int | None


# --- datasets ------------------------------------------------------------------------------


def list_datasets(db: Session) -> list[DatasetSummary]:
    subject_counts = db.execute(
        select(SideSubject.dataset_id, func.count()).group_by(SideSubject.dataset_id)
    )
    subjects = {row[0]: row[1] for row in subject_counts}
    item_counts = db.execute(
        select(SideSubject.dataset_id, func.count())
        .join(SideItem, SideItem.subject_id == SideSubject.id)
        .group_by(SideSubject.dataset_id)
    )
    items = {row[0]: row[1] for row in item_counts}
    return [
        DatasetSummary(dataset, subjects.get(dataset.id, 0), items.get(dataset.id, 0))
        for dataset in db.scalars(select(SideDataset).order_by(SideDataset.name))
    ]


def get_dataset(db: Session, dataset_id: uuid.UUID) -> SideDataset | None:
    return db.get(SideDataset, dataset_id)


def find_dataset(db: Session, name: str) -> SideDataset | None:
    return db.scalar(select(SideDataset).where(SideDataset.name == name))


def parameters_of(dataset: SideDataset) -> DatasetParameters:
    return DatasetParameters.model_validate(dataset.parameters)


def _check_scale(rating_min: int, rating_max: int) -> None:
    if rating_min < 1 or rating_max < rating_min:
        raise InvalidValueError("the rating scale needs 1 ≤ min ≤ max")


def create_dataset(
    db: Session,
    name: str,
    *,
    rating_min: int | None = None,
    rating_max: int | None = None,
    zero_unrated: bool = True,
    visibility: Visibility = Visibility.FRIENDS,
    parameters: DatasetParameters | None = None,
) -> SideDataset:
    if find_dataset(db, name) is not None:
        raise DuplicateNameError(f"a side dataset named {name!r} exists")
    defaults = load_defaults()
    low = defaults.rating_scale[0] if rating_min is None else rating_min
    high = defaults.rating_scale[1] if rating_max is None else rating_max
    _check_scale(low, high)
    dataset = SideDataset(
        name=name,
        rating_min=low,
        rating_max=high,
        zero_unrated=zero_unrated,
        visibility=visibility,
        parameters=(parameters or defaults.parameters).model_dump(mode="json"),
    )
    db.add(dataset)
    db.flush()
    return dataset


def update_dataset(
    db: Session,
    dataset: SideDataset,
    *,
    name: str | None = None,
    rating_min: int | None = None,
    rating_max: int | None = None,
    zero_unrated: bool | None = None,
    visibility: Visibility | None = None,
) -> SideDataset:
    if name is not None and name != dataset.name:
        if find_dataset(db, name) is not None:
            raise DuplicateNameError(f"a side dataset named {name!r} exists")
        dataset.name = name
    low = dataset.rating_min if rating_min is None else rating_min
    high = dataset.rating_max if rating_max is None else rating_max
    _check_scale(low, high)
    dataset.rating_min, dataset.rating_max = low, high
    if zero_unrated is not None:
        dataset.zero_unrated = zero_unrated
    if visibility is not None:
        dataset.visibility = visibility
    db.flush()
    return dataset


def delete_dataset(db: Session, dataset: SideDataset) -> None:
    db.delete(dataset)
    db.flush()


def set_parameters(db: Session, dataset: SideDataset, parameters: DatasetParameters) -> None:
    dataset.parameters = parameters.model_dump(mode="json")
    db.flush()


def set_dictionary(db: Session, dataset: SideDataset, rows: Sequence[DictionaryRow]) -> None:
    """Replace the DICTIONARY with `rows`, in that order."""
    categories = [row.category for row in rows]
    duplicates = sorted({c for c in categories if categories.count(c) > 1})
    if duplicates:
        raise DuplicateNameError(f"categories listed twice: {', '.join(duplicates)}")
    dataset.dictionary.clear()
    db.flush()  # delete the old rows before the unique (dataset, category) rows come back
    dataset.dictionary.extend(
        SideDictionaryEntry(
            category=row.category, group=row.group, source=row.source, position=position
        )
        for position, row in enumerate(rows)
    )
    db.flush()


def add_dictionary_entry(db: Session, dataset: SideDataset, row: DictionaryRow) -> None:
    if any(entry.category == row.category for entry in dataset.dictionary):
        raise DuplicateNameError(f"the dictionary already has {row.category!r}")
    dataset.dictionary.append(
        SideDictionaryEntry(
            category=row.category,
            group=row.group,
            source=row.source,
            position=len(dataset.dictionary),
        )
    )
    db.flush()


# --- subjects ------------------------------------------------------------------------------


def get_subject(db: Session, dataset: SideDataset, subject_id: uuid.UUID) -> SideSubject | None:
    subject = db.get(SideSubject, subject_id)
    return subject if subject is not None and subject.dataset_id == dataset.id else None


def _check_entry(db: Session, entry_id: uuid.UUID | None) -> None:
    if entry_id is not None and db.get(Entry, entry_id) is None:
        raise InvalidValueError("no such entry")


def add_subject(
    db: Session,
    dataset: SideDataset,
    label: str,
    short_label: str | None = None,
    entry_id: uuid.UUID | None = None,
) -> SideSubject:
    if any(subject.label == label for subject in dataset.subjects):
        raise DuplicateNameError(f"the dataset already has a subject {label!r}")
    _check_entry(db, entry_id)
    subject = SideSubject(
        label=label,
        short_label=short_label or label,
        position=len(dataset.subjects),
        entry_id=entry_id,
    )
    dataset.subjects.append(subject)
    db.flush()
    return subject


def update_subject(
    db: Session,
    subject: SideSubject,
    *,
    label: str | None = None,
    short_label: str | None = None,
    entry_id: uuid.UUID | None = None,
    unlink_entry: bool = False,
) -> SideSubject:
    if label is not None and label != subject.label:
        if any(other.label == label for other in subject.dataset.subjects):
            raise DuplicateNameError(f"the dataset already has a subject {label!r}")
        subject.label = label
    if short_label is not None:
        subject.short_label = short_label
    if unlink_entry:
        subject.entry_id = None
    elif entry_id is not None:
        _check_entry(db, entry_id)
        subject.entry_id = entry_id
    db.flush()
    return subject


def delete_subject(db: Session, subject: SideSubject) -> None:
    dataset = subject.dataset
    dataset.subjects.remove(subject)
    for position, other in enumerate(dataset.subjects):
        other.position = position
    db.flush()


def reorder_subjects(db: Session, dataset: SideDataset, subject_ids: Sequence[uuid.UUID]) -> None:
    """Set the SUBJECT order: `subject_ids` must list every subject of the dataset exactly once."""
    by_id = {subject.id: subject for subject in dataset.subjects}
    if len(subject_ids) != len(by_id) or set(subject_ids) != set(by_id):
        raise InvalidValueError("the order must list every subject of the dataset exactly once")
    for position, subject_id in enumerate(subject_ids):
        by_id[subject_id].position = position
    db.flush()
    db.expire(dataset, ["subjects"])


# --- items ---------------------------------------------------------------------------------


def get_item(db: Session, dataset: SideDataset, item_id: uuid.UUID) -> SideItem | None:
    item = db.get(SideItem, item_id)
    return item if item is not None and item.subject.dataset_id == dataset.id else None


def list_items(
    db: Session, dataset: SideDataset, subject: SideSubject | None = None
) -> list[SideItem]:
    """Items by subject position, then PLAY ORDER."""
    query = (
        select(SideItem)
        .join(SideSubject, SideItem.subject_id == SideSubject.id)
        .where(SideSubject.dataset_id == dataset.id)
        .order_by(SideSubject.position, SideItem.play_order)
    )
    if subject is not None:
        query = query.where(SideItem.subject_id == subject.id)
    return list(db.scalars(query))


def stats_input(db: Session, dataset: SideDataset) -> StatsInput:
    """The dataset as plain data for `mediary.side_datasets.stats` (three queries)."""
    items: dict[uuid.UUID, list[StatsItem]] = {}
    for item in list_items(db, dataset):
        items.setdefault(item.subject_id, []).append(
            StatsItem(id=item.id, name=item.name, category=item.category, rating=item.rating)
        )
    return StatsInput(
        subjects=tuple(
            StatsSubject(
                id=subject.id,
                label=subject.label,
                short_label=subject.short_label,
                items=tuple(items.get(subject.id, ())),
            )
            for subject in dataset.subjects
        ),
        dictionary=tuple(
            StatsCategory(category=row.category, group=row.group, source=row.source)
            for row in dataset.dictionary
        ),
        parameters=parameters_of(dataset),
        rating_min=dataset.rating_min,
        rating_max=dataset.rating_max,
        settings=load_defaults().stats,
    )


def check_rating(dataset: SideDataset, rating: int) -> None:
    if rating == 0 and dataset.zero_unrated:
        return
    if not dataset.rating_min <= rating <= dataset.rating_max:
        unrated = " (or 0 = not rated)" if dataset.zero_unrated else ""
        raise InvalidValueError(
            f"rating {rating} is off the scale "
            f"{dataset.rating_min} to {dataset.rating_max}{unrated}"
        )


def add_item(
    db: Session,
    subject: SideSubject,
    name: str,
    category: str,
    rating: int,
    *,
    image_path: str | None = None,
    note: str | None = None,
) -> SideItem:
    """Append an item at the end of its subject's PLAY ORDER."""
    check_rating(subject.dataset, rating)
    if any(item.name == name for item in subject.items):
        raise DuplicateNameError(f"{subject.label} already has an item {name!r}")
    item = SideItem(
        name=name,
        category=category,
        rating=rating,
        play_order=len(subject.items),
        image_path=image_path,
        note=note,
    )
    subject.items.append(item)
    db.flush()
    return item


def update_item(
    db: Session,
    item: SideItem,
    *,
    name: str | None = None,
    category: str | None = None,
    rating: int | None = None,
    image_path: str | None = None,
    note: str | None = None,
    clear: Sequence[Literal["image_path", "note"]] = (),
) -> SideItem:
    if name is not None and name != item.name:
        if any(other.name == name for other in item.subject.items):
            raise DuplicateNameError(f"{item.subject.label} already has an item {name!r}")
        item.name = name
    if category is not None:
        item.category = category
    if rating is not None:
        check_rating(item.subject.dataset, rating)
        item.rating = rating
    if image_path is not None:
        item.image_path = image_path
    if note is not None:
        item.note = note
    for field in clear:
        setattr(item, field, None)
    db.flush()
    return item


def delete_item(db: Session, item: SideItem) -> None:
    subject = item.subject
    subject.items.remove(item)
    for order, other in enumerate(subject.items):
        other.play_order = order
    db.flush()


def reorder_items(db: Session, subject: SideSubject, item_ids: Sequence[uuid.UUID]) -> None:
    """Set the PLAY ORDER: `item_ids` must list every item of the subject exactly once."""
    by_id = {item.id: item for item in subject.items}
    if len(item_ids) != len(by_id) or set(item_ids) != set(by_id):
        raise InvalidValueError("the order must list every item of the subject exactly once")
    for order, item_id in enumerate(item_ids):
        by_id[item_id].play_order = order
    db.flush()
    db.expire(subject, ["items"])


def _unused_upload(db: Session, image_path: str | None) -> str | None:
    """`image_path` when it is an uploaded image that no item uses any more, else None."""
    if uploaded_name(image_path) is None:
        return None
    users = db.scalar(select(func.count()).where(SideItem.image_path == image_path))
    return image_path if users == 0 else None


def set_item_image(db: Session, store: ItemImageStore, item: SideItem, data: bytes) -> str | None:
    """Store an uploaded image as the item's image. Returns the previous upload when no item uses
    it any more: the caller deletes its file after the commit (`store.discard`)."""
    try:
        image_path = store.save(data)
    except ImageError as error:
        raise InvalidValueError(str(error)) from error
    previous, item.image_path = item.image_path, image_path
    db.flush()
    return _unused_upload(db, previous)


def remove_item_image(db: Session, item: SideItem) -> str | None:
    """Clear the item's image (an upload or a sheet path); returns an upload left unused."""
    previous, item.image_path = item.image_path, None
    db.flush()
    return _unused_upload(db, previous)


def apply_changes(db: Session, dataset: SideDataset, changes: Sequence[ItemChange]) -> int:
    """Apply confirmed re-import changes (only `field` → `new` is used). Returns the count."""
    for change in changes:
        item = get_item(db, dataset, change.item_id)
        if item is None:
            raise InvalidValueError(f"no item {change.item!r} in this dataset")
        if change.field == "rating":
            if not isinstance(change.new, int):
                raise InvalidValueError(f"{change.item}: a rating must be a whole number")
            check_rating(dataset, change.new)
            item.rating = change.new
        elif change.field == "category":
            if not isinstance(change.new, str) or not change.new:
                raise InvalidValueError(f"{change.item}: a category must be text")
            item.category = change.new
        else:
            item.image_path = change.new if isinstance(change.new, str) else None
    db.flush()
    return len(changes)
